"""Serialize an already composed lesson; no equipment-specific prose templates."""

def lesson_text(lesson):
    return "\n\n".join(section["title"]+"\n"+section["text"] for section in lesson["sections"])
