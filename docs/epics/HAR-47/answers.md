# How the user wants the epic led

The rules the user gave for leading this epic. They hold for any session that leads it.

The questions of the phases, and every answer to them (the user's, and those given in the
user's place, with what each rests on), are in `questions.md`.

- 2026-12-20, taken over with `/sph-epic 47`: the plan and implement phases run on their agents' own model (Opus 5.5), stronger than the orchestrator's (Sonnet 5.5), for the whole epic. The reviewers keep their own models.
- 2026-12-20, during the plans of #51 and #52: one question at a time, in the conversation's text, not on cards, so that the user can discuss it. The next question waits until the current one is settled; questions that arrive meanwhile are queued, and the user is told how many wait. Reason, in the user's words: questions were sent before others were answered, and on cards a discussion lost its thread.
- 2026-12-20, during the alignment check of #51: in an alignment question, say what the plan chose, marked as the plan's choice (not as a recommendation). Reason: the user asked for it at three of five questions, and its option "follow the plan" means nothing without it.
- 2026-12-20: each message that waits for an answer holds the whole open question, with its options, even when it was asked before. Reason: a reminder that only named the question left the user unable to answer.
- 2026-12-20, how the user's questions are asked (agreed with the user, replaces the "in text, not on cards" line above):
  1. One card, one question. No new card while one is open or its discussion goes on; the others wait, and the user is told how many.
  2. The card holds the whole question and its options, the plan's choice or the orchestrator's recommendation marked. A card has four options at most, so "explain" is not one of them: the question ends with "Not clear? Answer \"explain\"", answered in the card's free text.
  3. A free answer on a card opens a discussion: answer it in text, and pass nothing on to the phase before the user settles.
  4. Before the card, a few lines of context in text: the links, and what the phase settled by itself.
  5. An alignment question marks the plan's choice on its option, and has no "don't care, follow the plan" option: with the plan's choice marked, it adds nothing. (The user, 2026-12-20.)
  6. A discussion with the user is never interrupted: while one is open, the phases' questions and reports wait silently, and a wake-up with nothing urgent says one line at most. What waits is shown once the discussion is settled. (The user, 2026-12-20: "c'est hyper chiant pour moi que tu interrompes nos discussions".)
  7. The phases' questions are kept in `questions.md`, beside this page: each with its task, its phase, its whole text and options, its state (for the user, for the orchestrator, in discussion, settled), and once settled who answered and the answer, with what an answer given in the user's place rests on. This page keeps only how the epic is led. At each change of it, one plain sentence (never a card, which would block the orchestrator) gives the count per task and phase, and asks "answer" or "ignore for now". At any moment the user may say to unstack them: one card per question, in this order: what blocks a merge or a pull request, then the implementations, then the plans; each answer is sent to its phase at once. `questions.md` is pushed at chosen moments, not at each change: at the end of a phase, when the user says "ignore", and before the orchestrator stops. (The user, 2026-12-20.)
- 2026-12-20: a sixth task added on the user's yes, #72, after #51 and #52: it writes in the harness how the orchestrator asks the user (rules 1 to 7 above), so that they hold for every epic.
- 2026-12-21: one release for the whole epic, after its last merge; none after each task.
- 2026-12-21: #70 (the phases on API credits, a follow-up of #52) stays out of the epic, and starts only after it: blocked by #47.
  8. For each question, the orchestrator gives its own view, apart from the phase's and signed as its own: the answer it thinks right and why, above all where it disagrees or the phase missed something; and the precisions to give the agent with the answer, offered as such ("A, telling it also to …"), which the user keeps or drops. The user always decides. (The user, 2026-12-21: the orchestrator was relaying what the agent said, where the manual "Orchestrator of the Orchestrator" used to give its view and precisions for the agent.)
