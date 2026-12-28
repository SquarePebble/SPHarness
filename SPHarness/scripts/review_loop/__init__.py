"""The code of the review ledger's commands, one module per step of the review loop.

``review_ledger.py`` is the command: its manual, its arguments, its answer. A
module here imports only those before it in this list:

- ``store``: the ledger file and the files of a review;
- ``vcs``: git and GitHub;
- ``findings``: what the record says of a finding or of the loop;
- ``story``: the story and its discoveries;
- ``changes``: what the task itself changed, text, test or code;
- ``verdicts``: the validation of the verifier's answer;
- ``reconcile``: what a finding becomes beside those already recorded;
- ``rounds``: ``start-round``;
- ``next_action``: ``next-round``;
- ``decisions``: ``set``, ``triage``, ``close-round``;
- ``followups``: ``followups``, ``followup``, where a review stands;
- ``recording``: ``consolidate``, ``add``;
- ``cap``: ``cap``;
- ``finish``: ``finish``, ``show``.

What starts git or ``gh`` is in ``vcs``, always reached by its name
(``vcs._git``): the tests replace it there, and every caller sees it. The other
definitions are imported by name, from the module that holds them: none is
given by another. A leading underscore means private to this package; a script
outside it uses the public names alone.
"""
