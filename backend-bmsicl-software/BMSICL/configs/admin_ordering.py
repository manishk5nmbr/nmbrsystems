ADMIN_REORDER = (
    # Keep original label and models
    "sites",
    # # Rename app
    # {'app': 'auth', 'label': 'Authorisation'},
    # # Reorder app models
    # {'app': 'auth', 'models': ('auth.User', 'auth.Group')},
    # # Exclude models
    # {'app': 'auth', 'models': ('auth.User', )},
    # # Cross-linked models
    # {'app': 'auth', 'models': ('auth.User', 'sites.Site')},
    # models with custom name
    {
        "app": "authentication",
        "label": "Users",
        "models": (
            "authentication.User",
            "auth.Group",
            # 'auth.Token',
        ),
    },
    {
        "app": "core_engine",
        "label": "Business Workspace",
        "models": (
            "core_engine.BizProfile",
            "core_engine.BizTeams",
            "core_engine.BizReviews",
        ),
    },
    {
        "app": "core_engine",
        "label": "Account",
        "models": (
            "core_engine.AccountModel",
            "core_engine.AccountAnalytics",
            "core_engine.WhitelabelConfig",
            "core_engine.CommonQR",
            "core_engine.WatermarkPresets",
            "core_engine.FTPCredentials",
            "core_engine.AudioPresets",
        ),
    },
    {
        "app": "core_engine",
        "label": "Financials",
        "models": (
            "core_engine.Products",
            "core_engine.Plans",
            "core_engine.Offers",
            "core_engine.Subscriptions",
            "core_engine.Transactions",
        ),
    },
    {
        "app": "core_engine",
        "label": "Events",
        "models": (
            "core_engine.EventsMain",
            "core_engine.EventSubs",
            "core_engine.EventApps",
            "core_engine.EventLocation",
            "core_engine.EventCollaboration",
            "core_engine.EventsAnalytics",
            "core_engine.EventsLimits",
        ),
    },
    {
        "app": "core_engine",
        "label": "Events - Media",
        "models": (
            "core_engine.Media",
            "core_engine.MediaDeletes",
            "core_engine.MediaFacRecUserIndex",
            "core_engine.MediaLikes",
            "core_engine.MediaAlbums",
            "core_engine.MediaDownloads",
            "core_engine.MediaMetadata",
        ),
    },
    {
        "app": "core_engine",
        "label": "Events - Gallery",
        "models": (
            "core_engine.EventGallery",
            "core_engine.GalleryViewer",
        ),
    },
    # {
    #     "app": "core_engine",
    #     "label": "Events - Quiz",
    #     "models": (
    #         "core_engine.Quiz",
    #         "core_engine.QuizQuestions",
    #         "core_engine.QuizAnswers",
    #     ),
    # },
    {
        "app": "core_engine",
        "label": "Others",
        "models": (
            "core_engine.ActivityTracker",
            "core_engine.ErrorPayloads",
            "egress_services.Messages",
            "migrations.Migration",
            "core_engine.ServiceConfig",
            "core_engine.Workflows",
        ),
    },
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
