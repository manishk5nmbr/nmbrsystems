ADMIN_REORDER = (
    # Authentication
    {
        "app": "authentication",
        "label": "Users",
        "models": (
            "authentication.User",
            "authentication.UserAccess",
            "auth.Group",
        ),
    },

    # Project & Master
    {
        "app": "report_gen",
        "label": "Project & Master",
        "models": (
            "report_gen.Project",
            "report_gen.Scheme",
            "report_gen.FacilityType",
            "report_gen.UnitMaster",
        ),
    },

    # Location
    {
        "app": "report_gen",
        "label": "Location",
        "models": (
            "report_gen.District",
            "report_gen.Constituency",
            "report_gen.Block",
            "report_gen.Subdivision",
            "report_gen.Panchayat",
            "report_gen.Country",
        ),
    },

    # Agency & Consultant
    {
        "app": "report_gen",
        "label": "Agency & Consultant",
        "models": (
            "report_gen.AgencyType",
            "report_gen.Agency",
            "report_gen.AgencyStatusEvent",
            "report_gen.ConsultantType",
            "report_gen.ConsultantMaster",
            "report_gen.ProjectConsultant",
        ),
    },

    # Approvals & Project Documents
    {
        "app": "report_gen",
        "label": "Approvals & Project Documents",
        "models": (
            "report_gen.TechnicalApproval",
            "report_gen.AdministrativeApproval",
            "report_gen.TechnicalSanction",
            "report_gen.BoqDetail",
            "report_gen.PreliminaryProjectDetail",
            "report_gen.ProjectDpr",
            "report_gen.AdministrativeRevision",
            "report_gen.TechnicalRevision",
            "report_gen.SupplementaryDetail",
        ),
    },

    # Tender & Agreement
    {
        "app": "report_gen",
        "label": "Tender & Agreement",
        "models": (
            "report_gen.TenderDetail",
            "report_gen.ProjectAgreement",
        ),
    },

    # Progress
    {
        "app": "report_gen",
        "label": "Progress",
        "models": (
            "report_gen.PhysicalWorkType",
            "report_gen.PhysicalProgressDetails",
            "report_gen.PhysicalProgressImage",
            "report_gen.PhysicalProgress",
            "report_gen.PhysicalProgressPhoto",
            "report_gen.FinancialProgress",
            "report_gen.ProjectMilestone",
        ),
    },

    # Financial
    {
        "app": "report_gen",
        "label": "Financial",
        "models": (
            "report_gen.FinancialProjection",
            "report_gen.ProjectBill",
            "report_gen.ProjectBillPayment",
        ),
    },

    # Events & Issues
    {
        "app": "report_gen",
        "label": "Events & Issues",
        "models": (
            "report_gen.ProjectEvent",
            "report_gen.EventImage",
            "report_gen.ProjectKeyFact",
            "report_gen.ProjectIssue",
            "report_gen.EventType",
            "report_gen.FactType",
            "report_gen.IssueCategory",
        ),
    },

    # Reports
    {
        "app": "report_gen",
        "label": "Reports",
        "models": (
            "report_gen.ReportRun",
            "report_gen.InteractivePreset",
            "report_gen.PresentationPreset",
            "report_gen.ReportColumnLayout",
        ),
    },

    # Import
    {
        "app": "report_gen",
        "label": "Import",
        "models": (
            "report_gen.ImportBatch",
            "report_gen.ImportIssue",
        ),
    },

    # System & Audit
    {
        "app": "report_gen",
        "label": "System & Audit",
        "models": (
            "report_gen.RecordAudit",
            "report_gen.ActivityEvent",
            "report_gen.SoftwareSetting",
        ),
    },

    # Migrations
    "migrations",

    # Celery
    {
        "app": "django_celery_beat",
        "label": "Celery",
        "models": (
            "django_celery_beat.PeriodicTask",
            "django_celery_beat.CrontabSchedule",
            "django_celery_beat.ClockedSchedule",
            "django_celery_beat.IntervalSchedule",
            "django_celery_beat.SolarSchedule",
        ),
    },
)
