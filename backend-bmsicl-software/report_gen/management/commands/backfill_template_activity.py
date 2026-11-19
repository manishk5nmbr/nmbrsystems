"""One-time backfill of template events from the row audit log.

    python manage.py backfill_template_activity --dry-run   # only report counts
    python manage.py backfill_template_activity             # write the events

``rg_record_audits`` keeps the state of a row BEFORE each save or delete, and
who made it. Comparing each snapshot with the next state gives the edits,
renames and shares. Creates come from the rows' ``created_date``.

Safe to run again: an audit row that already produced events is skipped, and
audit rows newer than the first live template event are left alone (the live
logging already recorded those saves).
"""

from datetime import datetime, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from report_gen.audit import RecordAudit, RecordAuditAction, snapshot_instance
from report_gen.models import (ActivityEvent, ActivitySource,
                               InteractivePreset, PresentationPreset)
from report_gen.template_activity import (TEMPLATE_MODELS, TemplateAction,
                                          write_change_events, write_event)


LIVE_MARGIN = timedelta(seconds=5)


def _parse_dt(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed


class Command(BaseCommand):
    help = "Fill Template Version Tracking history from the audit log (run once)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Work out the events and print the counts, but write nothing.",
        )

    def handle(self, *args, dry_run=False, **options):
        template_events = ActivityEvent.objects.filter(source=ActivitySource.TEMPLATE)
        # Live events have no "backfilled" key at all. exclude(meta__backfilled=True)
        # would miss them on PostgreSQL (a missing key is NULL, and NOT NULL is not
        # true), so look for the key itself.
        first_live = (
            template_events.exclude(meta__has_key="backfilled")
            .order_by("created_date")
            .values_list("created_date", flat=True)
            .first()
        )
        # One save writes its audit row a few milliseconds BEFORE its live event
        # (pre_save vs post_save), so the first live save's own audit row would
        # sit just before first_live. Stop a little earlier to leave it out.
        cutoff = first_live - LIVE_MARGIN if first_live else timezone.now()
        go_live = (
            RecordAudit.objects.order_by("created_on")
            .values_list("created_on", flat=True)
            .first()
        )
        if go_live is None:
            self.stdout.write("The audit log is empty; nothing to backfill.")
            return
        done_audits = set(
            template_events.filter(meta__backfilled=True).values_list(
                "meta__audit_id", flat=True
            )
        )
        created_keys = set(
            template_events.filter(meta__action=TemplateAction.CREATE).values_list(
                "entity_type", "entity_id"
            )
        )

        # Collect first, then write oldest first: edit sessions and "first share"
        # depend on the events written before them.
        planned = []
        for model in (InteractivePreset, PresentationPreset):
            planned.extend(
                self._plan_model(model, cutoff, go_live, done_audits, created_keys)
            )
        planned.sort(key=lambda item: item[0])

        counts = {}
        with transaction.atomic():
            for _at, write in planned:
                for event in write():
                    action = (event.meta or {}).get("action")
                    counts[action] = counts.get(action, 0) + 1
            if dry_run:
                transaction.set_rollback(True)

        summary = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "none"
        self.stdout.write(
            f"{'Would write' if dry_run else 'Wrote'} {sum(counts.values())} events "
            f"({summary}). Audit log starts {timezone.localtime(go_live):%d/%m/%Y}; "
            f"backfilled up to {timezone.localtime(cutoff):%d/%m/%Y %H:%M}."
        )

    def _plan_model(self, model, cutoff, go_live, done_audits, created_keys):
        name = model.__name__
        entity_type = TEMPLATE_MODELS[name][0]
        current = {row.pk: snapshot_instance(row) for row in model.objects.all()}
        audits = {}
        for audit in RecordAudit.objects.filter(table_name=model._meta.db_table).order_by(
            "record_id", "id"
        ):
            audits.setdefault(audit.record_id, []).append(audit)

        planned = []
        record_ids = set(current) | set(audits)
        for record_id in record_ids:
            rows = audits.get(record_id, [])
            first_state = rows[0].snapshot if rows else current.get(record_id) or {}
            created = _parse_dt(first_state.get("created_date"))
            if (
                created
                and go_live <= created < cutoff
                and (entity_type, record_id) not in created_keys
            ):
                planned.append(
                    (created, self._create(entity_type, record_id, first_state, created))
                )
            for index, audit in enumerate(rows):
                if audit.created_on >= cutoff or audit.id in done_audits:
                    continue
                extra = {"backfilled": True, "audit_id": audit.id}
                if audit.action == RecordAuditAction.DELETE:
                    planned.append(
                        (
                            audit.created_on,
                            self._delete(entity_type, record_id, audit, extra),
                        )
                    )
                    continue
                after = rows[index + 1].snapshot if index + 1 < len(rows) else current.get(
                    record_id
                )
                if after is None:
                    continue
                planned.append(
                    (
                        audit.created_on,
                        self._change(name, record_id, audit, after, extra),
                    )
                )
        return planned

    @staticmethod
    def _create(entity_type, record_id, state, created):
        def write():
            return [
                write_event(
                    entity_type=entity_type,
                    entity_id=record_id,
                    title=state.get("title") or "",
                    action=TemplateAction.CREATE,
                    actor=state.get("created_by_id"),
                    # Every template is created private.
                    is_global=False,
                    at=created,
                    extra={"backfilled": True},
                )
            ]

        return write

    @staticmethod
    def _delete(entity_type, record_id, audit, extra):
        def write():
            state = audit.snapshot or {}
            return [
                write_event(
                    entity_type=entity_type,
                    entity_id=record_id,
                    title=state.get("title") or "",
                    action=TemplateAction.DELETE,
                    actor=audit.actor_id,
                    is_global=bool(state.get("is_global")),
                    at=audit.created_on,
                    extra={**extra, "created_date": state.get("created_date")},
                )
            ]

        return write

    @staticmethod
    def _change(model_name, record_id, audit, after, extra):
        def write():
            return write_change_events(
                model_name,
                record_id,
                audit.snapshot or {},
                after,
                actor=audit.actor_id,
                at=audit.created_on,
                extra=extra,
            )

        return write
