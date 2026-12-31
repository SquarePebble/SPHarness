"""The phases and their sessions, with what is specific to Claude Code.

:mod:`launchers.phases`: the phases, the agent of each, and the lines that a led phase and its leader write;
:mod:`launchers.sessions`: the record of a task's sessions and runs, and the files of the archive guard;
:mod:`launchers.pin`: the phase pin, and the rules that deny the command of the API key;
:mod:`launchers.claude_cli`: the ``claude`` commands and what they print, and which session this one is;
:mod:`launchers.transcripts`: the conversations that Claude Code keeps;
:mod:`launchers.phase_launch`: the launch and the resume of a phase;
:mod:`launchers.sweep`: the sessions whose worktree is gone, and the notices of the archived ones.

Of the last five, each uses only those above it. Claude Code is known elsewhere too: by the hook scripts
``session_guard.py`` and ``led_phase.py``, and by ``run_phase.py`` and ``run_reviewers.py``, which start ``claude``
themselves. The sessions that lead no phase, of ``epic_session.py`` and of ``adopt.py``, start by
:func:`launchers.phase_launch.start_session`.
"""
