from django.contrib.auth.models import BaseUserManager

class MyManager(BaseUserManager):
    """
    Custom manager for the EthioTrust Platform.
    This manager handles user creation using phone numbers as the primary identifier,
    while also supporting email-based social authentication and Trust Level logic.
    """

    def create_user(self, phone_number=None, email=None, password=None, **extra_fields):
        """
        Creates and saves a User with the given phone number or email.
        Default trust_level is set to 1 (Basic Registered User).
        """
        if not phone_number and not email:
            raise ValueError('The User must have either a phone number or an email address')

        # Normalize email address to lowercase
        if email:
            email = self.normalize_email(email)

        # Set default values based on EthioTrust Logic (Document Section 3.4.2.1)
        extra_fields.setdefault('trust_level', 1)
        extra_fields.setdefault('fayda_status', False)

        user = self.model(
            phone_number=phone_number,
            email=email,
            **extra_fields
        )

        # If it's a social login, the password might be empty initially
        if password:
            user.set_password(password)
        else:
            # Sets an unusable password for OAuth-based registrations
            user.set_unusable_password()

        user.save(using=self._db)
        return user

    def create_superuser(self, phone_number, password=None, **extra_fields):
        """
        Creates and saves a Superuser with the given phone number and password.
        Superusers are granted Trust Level 3 by default.
        """
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('trust_level', 3)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(phone_number=phone_number, password=password, **extra_fields)

    def create_ngo_admin(self, phone_number, email, password, **extra_fields):
        """
        Helper method to create an NGO Administrator.
        NGO Admins are manually verified and assigned Trust Level 3 directly.
        """
        extra_fields.setdefault('trust_level', 3)
        extra_fields.setdefault('is_staff', True)
        
        return self.create_user(
            phone_number=phone_number, 
            email=email, 
            password=password, 
            **extra_fields
        )