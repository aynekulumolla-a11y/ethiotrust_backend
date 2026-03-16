"""
Admin configurations for the Core module.

Since most models in this module are abstract, they are not registered here.
Concrete models that inherit from them will be registered in their respective 
app's admin.py.
"""

from django.contrib import admin

# Register your concrete core models here.
# Example: admin.site.register(SystemConfiguration)

admin.site.site_header = "EthioTrust Admin Portal"
admin.site.site_title = "EthioTrust Management"
admin.site.index_title = "Welcome to EthioTrust Control Center"