"""Explicit store policy: worker service access never grants developer measurement access."""
import os

def service_admin(user):
    return user['role']=='admin' or (user['role']=='worker' and os.environ.get('WORKER_SERVICE_ACCESS_ENABLED')=='1')

def assessment_export(user):
    return user['role']=='developer' or service_admin(user)
