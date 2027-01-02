"""The password rules of Django, in simple words."""

from django.contrib.auth import password_validation as rules


class NotLikeYourName(rules.UserAttributeSimilarityValidator):
    def get_error_message(self):
        return "This is too much like your name or username. Choose something else."

    def get_help_text(self):
        return "Do not use your name or username."


class LongEnough(rules.MinimumLengthValidator):
    def get_error_message(self):
        return f"This is too short. Use {self.min_length} characters or more."

    def get_help_text(self):
        return f"Use {self.min_length} characters or more."


class NotCommon(rules.CommonPasswordValidator):
    def get_error_message(self):
        return (
            "Many people use this password, so it is easy to guess. Choose another one."
        )

    def get_help_text(self):
        return "Do not use a password that is easy to guess, like password123."


class NotOnlyNumbers(rules.NumericPasswordValidator):
    def get_error_message(self):
        return "This has numbers only. Add some letters."

    def get_help_text(self):
        return "Use letters too, not only numbers."
