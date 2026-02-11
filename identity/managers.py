from django.contrib.auth.models import BaseUserManager

class MyManager(BaseUserManager):
    """
    Custom manager for the EthioTrust Platform (Section 3.4.2.1).
    Handles identity creation for Donors, Campaigners, NGO Staff, and Super Admins.
    """

    def create_user(self, phone_number=None, email=None, password=None, **extra_fields):
        """
        Creates a basic user (Level 1). 
        Password hashing is handled by user.set_password().
        """
        if not phone_number and not email:
            raise ValueError('The User must have either a phone number or an email address')

        if email:
            email = self.normalize_email(email)

        # Default values for all new registrations (Section 1.4)
        extra_fields.setdefault('trust_level', 1) # Level 1: Registered
        extra_fields.setdefault('fayda_status', False)
        extra_fields.setdefault('is_active', True)

        user = self.model(
            phone_number=phone_number,
            email=email,
            **extra_fields
        )

        if password:
            user.set_password(password) # Password Hashing happens here
        else:
            user.set_unusable_password() # For Social/OAuth logins

        user.save(using=self._db)
        return user

    def create_superuser(self, phone_number, password=None, **extra_fields):
        """
        Creates a Platform Admin. 
        Superusers are verified by default (Level 2).
        """
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('trust_level', 2) # Level 2: Verified

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(phone_number=phone_number, password=password, **extra_fields)

    def create_ngo_user(self, phone_number, email, password, **extra_fields):
        """
        Helper method for creating NGO Staff/Admins.
        NGO staff are verified entities (Level 2) and have staff access.
        """
        # NGO Admins represent the institution, so they are pre-verified.
        extra_fields.setdefault('trust_level', 2) # Level 2: Verified
        extra_fields.setdefault('is_staff', True) # Required to access NGO dashboards
        
        return self.create_user(
            phone_number=phone_number, 
            email=email, 
            password=password, 
            **extra_fields
        )