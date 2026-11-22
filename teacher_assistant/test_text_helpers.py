import unittest

from teacher_assistant.services.text import (
    lesson_body_plain_text,
    parse_prior_conversation,
    resolve_assistant_context,
)


class TeacherAssistantTextTests(unittest.TestCase):
    def test_lesson_body_keeps_paragraphs(self):
        raw = (
            '[{"type":"heading","content":[{"type":"text","text":"Singular and Plural Nouns"}]},'
            '{"type":"paragraph","content":[{"type":"text","text":"A noun names a person, place, or thing."}]}]'
        )
        self.assertEqual(
            lesson_body_plain_text(raw),
            "Singular and Plural Nouns\nA noun names a person, place, or thing.",
        )

    def test_empty_context_uses_the_lesson_body(self):
        body = '[{"type":"paragraph","content":[{"type":"text","text":"Nouns name things."}]}]'
        self.assertEqual(
            resolve_assistant_context(teacher_context="  ", lesson_body=body),
            "Nouns name things.",
        )

    def test_teacher_paste_wins(self):
        self.assertEqual(
            resolve_assistant_context(
                teacher_context="Use this note.",
                lesson_body='[{"type":"paragraph","content":[{"text":"Ignore me"}]}]',
            ),
            "Use this note.",
        )

    def test_prior_lines_become_a_list(self):
        raw = "student: a thing\nassistant: Name the kinds.\nstudent: person, place, thing"
        self.assertEqual(
            parse_prior_conversation(raw),
            [
                {"role": "student", "content": "a thing"},
                {"role": "assistant", "content": "Name the kinds."},
                {"role": "student", "content": "person, place, thing"},
            ],
        )


if __name__ == "__main__":
    unittest.main()
