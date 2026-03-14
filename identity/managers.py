from django.contrib.auth.models import BaseUserManager

class MyManager(BaseUserManager):
    """
    Custom manager for the EthioTrust Platform.
    ኢሜልን እንደ ዋና መታወቂያ (Primary Identifier) ይጠቀማል።
    """

    def create_user(self, email, password=None, phone_number=None, **extra_fields):
        """
        መደበኛ ተጠቃሚ ለመፍጠር።
        """
        if not email:
            raise ValueError('ተጠቃሚው የግዴታ ኢሜል ሊኖረው ይገባል።')
        
        email = self.normalize_email(email).lower()
        
        # ነባሪ እሴቶች (Section 1.4)
        extra_fields.setdefault('trust_level', 1)
        extra_fields.setdefault('is_active', True) # በዴቨሎፕመንት ጊዜ እንዲቀልህ True አድርገው

        user = self.model(
            email=email,
            phone_number=phone_number,
            **extra_fields
        )

        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()

        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """
        Platform Super Admin ለመፍጠር (በኢሜል ይጠቀማል)።
        """
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('trust_level', 2) # Superuser Level 2 ነው

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        # እዚህ ጋር phone_number ሳይሆን email መጀመሪያ መግባት አለበት
        return self.create_user(email=email, password=password, **extra_fields)

    def create_ngo_user(self, email, password, **extra_fields):
        """
        NGO Staff/Admins ለመፍጠር።
        """
        extra_fields.setdefault('trust_level', 2)
        extra_fields.setdefault('is_staff', True)
        
        return self.create_user(
            email=email, 
            password=password, 
            **extra_fields
        )