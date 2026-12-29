from django import template

from offices import rates

register = template.Library()
register.filter("period", rates.period)
