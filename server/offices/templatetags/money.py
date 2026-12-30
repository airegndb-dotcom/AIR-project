from django import template

from offices import lease

register = template.Library()
register.filter("inr", lease.inr)
register.filter("inr_rate", lease.inr_rate)
register.filter("quantity", lease.quantity)
