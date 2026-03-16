"""
Core Abstract Models for EthioTrust System.

This module provides reusable base classes for other models across the system
to ensure consistency in auditing, status management, and security.
"""

import uuid
from django.db import models

class TimeStampedModel(models.Model):
    """
    An abstract base class model that provides self-updating
    'created_at' and 'updated_at' fields.
    """
    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,  # Added index for performance in audit logs
        help_text="The timestamp when the record was first created."
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text="The timestamp when the record was last modified."
    )

    class Meta:
        abstract = True
        ordering = ['-created_at']  # Default to newest first


class ActivatableModel(models.Model):
    """
    An abstract base class model for entities that can be toggled on or off.
    Useful for status management of NGOs and Campaigns.
    """
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Indicates if the record is currently active or disabled."
    )

    class Meta:
        abstract = True


class UUIDModel(models.Model):
    """
    An abstract base class model that provides a Universally Unique Identifier (UUID).
    Recommended for public-facing URLs and external API integration for security.
    """
    uuid = models.UUIDField(
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True
    )

    class Meta:
        abstract = True