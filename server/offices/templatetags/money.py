from django import template

from offices import lease

register = template.Library()
register.filter("inr", lease.inr)
register.filter("quantity", lease.quantity)
