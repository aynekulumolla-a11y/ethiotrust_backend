from django.db import models
import uuid

class TimeStampedModel(models.Model):
    """
    Abstract model to provide self-updating 'created_at' and 'updated_at' fields.
    Referenced from Section 3.4.2: All logical entities require timestamp tracking 
    for audit trails.
    """
    created_at = models.DateTimeField(
        auto_now_add=True, 
        help_text="The timestamp when the record was first created."
    )
    updated_at = models.DateTimeField(
        auto_now=True, 
        help_text="The timestamp when the record was last modified."
    )

    class Meta:
        abstract = True


class ActivatableModel(models.Model):
    """
    Abstract model for entities that can be toggled on/off.
    Relevant for NGO verification and Campaign status management (Section 3.4.2.2).
    """
    is_active = models.BooleanField(
        default=True,
        help_text="Indicates if the record is currently active or disabled."
    )

    class Meta:
        abstract = True


class UUIDModel(models.Model):
    """
    Provides a Universally Unique Identifier (UUID) instead of plain Integers 
    for security where needed, though the document uses INT PKs, UUIDs are 
    recommended for public-facing URLs.
    """
    uuid = models.UUIDField(
        default=uuid.uuid4, 
        editable=False, 
        unique=True
    )

    class Meta:
        abstract = True