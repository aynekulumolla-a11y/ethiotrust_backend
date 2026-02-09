import uuid
from django.db import models

class BaseModel(models.Model):
    """
    EthioTrust Core Base Model
    --------------------------
    This model provides global fields inherited by all 17 entities.
    
    1. UUID Primary Key: Enhances security by making record IDs unpredictable (NFR-2.4.1).
    2. Created At: Compliance with 3.4.2.1 for forensic tracking.
    3. Updated At: Compliance with 3.4.2.1 for change management tracking.
    """
    
    # 1. Primary Key using UUID (v4)
    # Instead of sequential IDs (1, 2, 3), UUIDs prevent attackers from 
    # guessing the number of users or campaigns in the system.
    id = models.UUIDField(
        primary_key=True, 
        default=uuid.uuid4, 
        editable=False,
        help_text="Unique identifier across the entire platform."
    )

    # 2. Created Timestamp (Section 3.4.2.1: created_at)
    # Automatically set when the record is first created.
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="The exact timestamp when the record was initiated."
    )

    # 3. Updated Timestamp (Section 3.4.2.1: updated_at)
    # Automatically updated every time the save() method is called.
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text="Tracks the last time the record was modified."
    )

    class Meta:
        # This tells Django not to create a table for this model
        abstract = True
        # Orders records by creation date by default (Newest first)
        ordering = ['-created_at']