from django.db import models

class CampaignCategory(models.Model):
    # በ Serializer ላይ 'slug_field=name' ስላልን እዚህም 'name' መሆኑ ትክክል ነው
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        db_table = 'campaign_category'
        verbose_name_plural = "Campaign Categories"

    def __str__(self):
        return self.name
