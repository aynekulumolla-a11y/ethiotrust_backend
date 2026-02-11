from django.db import models
class CampaignCategory(models.Model):
    name = models.CharField(max_length=100)
    class Meta:
        managed = True # ወይም False ማድረግ ትችላለህ ለጊዜው