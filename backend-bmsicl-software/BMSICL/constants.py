class CustomExceptions:
    NULL_VARS = [None, "None", "null", "undefined", "", " ", "N/A", "NaN"]
    API_ERROR = (
        "For assistance, kindly send us a message at +918287956505 or send us an email."
    )
    NOTIF_FAIL = (
            "We're unable to deliver messages to you from any of our available channels. "
            + API_ERROR
    )
    NOTIF_UNREACHABLE = (
        "Both email and phone number are corrupt. Unable to send notification."
    )

    R_ADDR_IS_ADDED = (
        "This is already added to your account. No further action required."
    )
    ACCOUNT_EXISTS = (
            "An active account already exists for this. Kindly provide a different alternative. "
            + API_ERROR
    )
    ACCOUNT_UNAUTHORIZED = "You are not authorized to perform this action. " + API_ERROR
    INVALID_PHONE_NUMBER = "Invalid phone number."
    INVALID_EMAIL = "Invalid Email."
    INVALID_OTP = "Invalid OTP!"

    INVALID_GRANT = "Either the username or password is incorrect."
    VALUE_TOO_LONG = "Value too long!"
    UNIQUE_VIOLATION = "Duplicate entry! Already exists!"
    FK_ERROR = "Foreign Key Violation - This data point is referenced by other entities in other modules."
    INVALID_TOKEN = "Your previous session has ended. Please logout and login ended."

    BIZ_SINGLE_COLLAB_CONSTRAINT = (
            "User is already added to another business. " + API_ERROR
    )
    INVITE_INVALID = "Kindly login from the email address to which the invite was sent."
    STORAGE_QUOTA_REACHED = (
            "Plan limit exceeded for storage. Kindly upgrade your plan or " + API_ERROR
    )
    GUEST_QUOTA_REACHED = (
            "Plan limit exceeded for guests. Kindly upgrade your plan or " + API_ERROR
    )
    BIZ_DO_NOT_EXIST = "Business does not exist " + API_ERROR
    BIZ_ACCOUNT_IS_LOCKED = (
        "Your account is locked. To resume services, please upgrade your plan."
    )

    PAYMENT_SERVICE_DOWN = (
            "We are currently experiencing technical issues on our payment portal. Please check back soon. "
            + API_ERROR
    )
    PAYMENT_FAILURE = "Unable to reconcile payment."
    PAYMENT_ALREADY_PROCESSED = "Payment is already processed to SUCCESS."
    PAYMENT_PAYLOAD_MISMATCH = "Payload mismatch!"
    PAYMENT_PAYLOAD_INCOMPLETE = "Payload does not have txn and plan data!"
    PAYMENT_CHECKOUT_ABANDONED = "Payment cancelled by user."

    INVALID_GALLERY = "Invalid gallery url!"
    INVALID_URL = "Invalid url!"
    UNAUTHORIZED = "Unauthorized API Call!"

    CUSTOM_BRANDING_FORM_ERROR = "Please select sub-domain or custom domain first."

    CELERY_NUDGE_DELAYED = "More than 2 hours have elapsed. Not sending Nudge"

    FACREG_SELFIE_REQUIRED = (
        "Kindly head over to your profile section and upload a selfie."
    )
    FACREG_SELFIE_REQUIRED_GALLERY = "Kindly upload your selfie to find your photos."
    FACREG_SELFIE_QUALITY_FAIL = "We couldn't detect your face. Kindly re-upload your selfie with only your face and taken under good light conditions."
    FACREG_SELFIE_MORE_THAN_ONE = "We have detected more than 1 face. Kindly re-upload your selfie with only your face and taken under good light conditions."
    FACREG_SELFIE_POOR_LIGHT = "We have identified poor light conditions. Kindly re-upload your selfie with only your face and taken under good light conditions."
    SERVICE_UNDER_MTN = (
        "We are upgrading our servers. Please check back soon in half an hour."
    )
    EVENT_UNDER_MTN = "We're upgrading this event to enhance performance. During this time, media updates are temporarily disabled on this event. Please try again in an hour."

    DOWNLOAD_NOT_FOUND = "OTP expired or invalid. Kindly request a fresh download."
    DOWNLOAD_EXPIRED = "Download expired! More than 7 days have elapsed. Kindly request a fresh download."

    FTP_SERVICE_DOWN = (
        "We are currently upgrading the FTP servers. Please check back soon."
    )


class ENVIRONMENTS:
    DEV = "DEV"
    UAT = "UAT"
    PRODUCTION = "PRODUCTION"


class DateFormats:
    Readable = "%d-%b-%Y"


class Gender:
    # Refer - https://medium.com/wttj-tech/a-gradual-ux-approach-to-design-gender-inclusive-forms-3071a49a45c

    GENDER_TYPES = (
        ("M", "Male"),
        ("F", "Female"),
        ("NB", "Non Binary"),
        (" ", "Rather Not Say"),
    )


class ProjectStatus:
    REGISTERED = "registered"
    BOQ_UPLOADED = "boq_uploaded"
    BOQ_SUBMITTED = "boq_submitted"
    ADMIN_APPROVAL_PENDING = "admin_approval_pending"
    ADMIN_APPROVAL_SUBMITTED = "admin_approval_submitted"
    DPR_PENDING = "dpr_pending"
    DPR_SUBMITTED = "dpr_submitted"
    NIT_RECORDED = "nit_recorded"
    LOA_PENDING = "loa_pending"
    LOA_SUBMITTED = "loa_submitted"
    AGREEMENT_PENDING = "agreement_pending"
    AGREEMENT_SUBMITTED = "agreement_submitted"
    TS_PENDING = "ts_pending"
    TS_SUBMITTED = "ts_submitted"
    WORK_ORDER_PENDING = "work_order_pending"
    WORK_ORDER_SUBMITTED = "work_order_submitted"
    READY_TO_START = "ready_to_start"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    DROPPED = "dropped"

    CHOICES = (
        (REGISTERED, "Registered"),
        (BOQ_UPLOADED, "BOQ Uploaded"),
        (BOQ_SUBMITTED, "BOQ Submitted"),
        (ADMIN_APPROVAL_PENDING, "Admin Approval Pending"),
        (ADMIN_APPROVAL_SUBMITTED, "Admin Approval Submitted"),
        (DPR_PENDING, "DPR Pending"),
        (DPR_SUBMITTED, "DPR Submitted"),
        (NIT_RECORDED, "NIT Recorded"),
        (LOA_PENDING, "LOA Pending"),
        (LOA_SUBMITTED, "LOA Submitted"),
        (AGREEMENT_PENDING, "Agreement Pending"),
        (AGREEMENT_SUBMITTED, "Agreement Submitted"),
        (TS_PENDING, "Technical Sanction Pending"),
        (TS_SUBMITTED, "Technical Sanction Submitted"),
        (WORK_ORDER_PENDING, "Work Order Pending"),
        (WORK_ORDER_SUBMITTED, "Work Order Submitted"),
        (READY_TO_START, "Ready to Start"),
        (IN_PROGRESS, "In Progress"),
        (COMPLETED, "Completed"),
        (DROPPED, "Dropped"),
    )


class WorkflowDocumentStatus:
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    SUBMITTED = "submitted"
    SAVED = "saved"
    FORWARDED = "forwarded"

    ESTIMATION_CHOICES = (
        (DRAFT, "Draft"),
        (CONFIRMED, "Confirmed"),
        (SUBMITTED, "Submitted"),
    )

    STAGE_CHOICES = (
        (DRAFT, "Draft"),
        (SUBMITTED, "Submitted"),
    )

    BILL_CHOICES = (
        (DRAFT, "Draft"),
        (SAVED, "Saved"),
        (FORWARDED, "Forwarded"),
    )


class BillType:
    PART_BILL = "part_bill"
    FINAL_BILL = "final_bill"

    CHOICES = (
        (PART_BILL, "Part Bill"),
        (FINAL_BILL, "Final Bill"),
    )


class DocumentType:
    REGISTRATION = "registration"
    BOQ_SUPPORT = "boq_support"
    MILESTONE = "milestone"
    OTHER = "other"

    CHOICES = (
        (REGISTRATION, "Registration"),
        (BOQ_SUPPORT, "BOQ Support"),
        (MILESTONE, "Milestone"),
        (OTHER, "Other"),
    )


class MilestoneStatus:
    PENDING = "pending"
    COMPLETED = "completed"

    CHOICES = (
        (PENDING, "Pending"),
        (COMPLETED, "Completed"),
    )
