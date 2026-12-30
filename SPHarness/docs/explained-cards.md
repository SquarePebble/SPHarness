# Explaining a question before its card

Read this right before you write what the user reads to decide: the message
before a card, and the card. In an epic, `epic_ledger.py explain` takes it as
one JSON object, and makes both; with no ledger, write them by hand, with the
same parts.

The user knows the project, not the task: they have read neither its story nor
its code, and may be on their phone, hours later. Each text is in their
language, in their words, and stands alone.

| Key | What it says | Not enough |
|---|---|---|
| `task` | the number, the name, and what the task is for | the number alone |
| `question` | what is to decide, in one sentence that the user would say | the phase's words, a name from the code |
| `why` | what happened, and what makes it a choice: what is at stake for them | "the phase asks it", "a decision is needed" |
| `options` | `label`: the choice, in a few words, with no letter; `does`: what changes for the user, its cost included | the label said again, "simpler" with no "than what" |
| `example` | one real case, with what each option gives; `null` when none helps | a definition |
| `settled` | what the phase decided by itself around the question; `null` when nothing | "see the story" |
| `links` | what the user may open: the story, the pull request | a path on the computer |
| `view` | `answer`: yours, with the precisions for the agent, said as such; `why`: what decides it, and where you depart from the phase | "I agree with the phase" |

**The options** of the phase all stay, in its order, so under its letters, even
one that a discussion ruled out. One of your own comes last; when four are there
already, it goes in your view. `my_option` is the letter of your view, `phase_option` that of what the
phase recommends, or of the story's choice; `null` when no option holds it. The
answer sent to a phase holds the option's words, never its letter alone.

**Your view** judges the question too, not only its options: a better answer
that nobody offered, a question badly framed or needless, what the phase missed.

```json
{
  "task": "#12, Export the report, so that it can be sent by mail",
  "question": "When a report is too large for a mail, what does the export do?",
  "why": "Most mail services refuse a file above 25 MB, which a report with its pictures passes at about 40 pages. Today, the mail would never arrive, and nobody would know.",
  "options": [
    {"label": "Shrink the pictures", "does": "The mail always leaves, with pictures that are less sharp once printed."},
    {"label": "Send a link", "does": "The pictures stay sharp, but the reader needs an account to open the report."}
  ],
  "example": "60 photos make a file of 38 MB. With A, it leaves at 9 MB; with B, the client gets a link, and must sign in.",
  "settled": "The user is told the size before the mail leaves, whatever the answer.",
  "links": ["[The plan](https://example.org/plan)"],
  "view": {
    "answer": "A, telling the agent to keep the sharp version in the report itself",
    "why": "your clients have no account, so a link would stop them; the phase prefers B for the quality alone"
  },
  "my_option": "A",
  "phase_option": "B"
}
```
