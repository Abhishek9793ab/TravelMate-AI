import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_URL = re.compile(r"(https?://[^\s<]+)")


@register.filter(name="chat_format")
def chat_format(value):
    """Safe mini-markdown for chat bubbles: **bold**, new lines, links."""
    text = escape(value or "")
    text = _BOLD.sub(r"<strong>\1</strong>", text)
    text = _URL.sub(
        r'<a href="\1" target="_blank" rel="noopener noreferrer" '
        r'style="color:#0b4fb3;text-decoration:underline">\1</a>',
        text,
    )
    text = re.sub(r"(?<![\w>])(/(?:bookings|railway|rag|chatbot)/[\w\-/?=&%.]*)",
                  r'<a href="\1" style="color:#0b4fb3;text-decoration:underline">\1</a>',
                  text)
    text = text.replace("\r\n", "\n").replace("\n", "<br>")
    return mark_safe(text)
