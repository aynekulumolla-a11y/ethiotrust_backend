# audit/tasks.py
from celery import shared_task
from identity.services import ComplianceService # Identityን እንጠራለን

@shared_task(name="midnight_compliance_check")
def run_ngo_compliance_policeman():
    """
    ይህ ታስክ በየቀኑ 'Identity' ውስጥ ያለውን የፖሊስ ስራ እንዲሰራ ያዝዛል።
    """
    locked_count = ComplianceService.run_daily_lock_check()
    return f"Compliance check completed. {locked_count} NGOs locked."