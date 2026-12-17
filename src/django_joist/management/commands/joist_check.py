"""joist check: an alias for ``joist_doctor``.

Django has no command aliases, so this module reuses the doctor's command
class whole: the same options, output and exit codes (0 clean, 1 findings at
or above the fail level, 2 a configuration or snapshot error).
"""

from __future__ import annotations

from .joist_doctor import Command as DoctorCommand


class Command(DoctorCommand):
    help = "Alias for joist_doctor. " + DoctorCommand.help
