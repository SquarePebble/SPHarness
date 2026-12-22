# How the user wants the epic led

The rules the user gave for leading this epic. They hold for any session that leads it. #72 writes
them in the harness, for every epic. What happened, and why each rule, is in `README.md`, "How the
orchestrator asks the user".

The questions of the phases, and every answer to them (the user's, and those given in the user's
place, with what each rests on), are in `questions.md`.

## How the orchestrator leads the user

1. One card, one question. No new card while one is open or its discussion goes on; the others wait, and the user is told how many.
2. The card holds the whole question and its options, the plan's choice or the orchestrator's recommendation marked. A card has four options at most, so "explain" is not one of them: the question ends with "Not clear? Answer \"explain\"", answered in the card's free text.
3. A free answer on a card opens a discussion: answer it in text, and pass nothing on to the phase before the user settles.
4. Before the card, a few lines of context in text: the links, and what the phase settled by itself.
5. An alignment question marks the plan's choice on its option, and has no "don't care, follow the plan" option: with the plan's choice marked, it adds nothing. (The user, 2026-12-20.)
6. A discussion with the user is never interrupted: while one is open, the phases' questions and reports wait silently, and a wake-up with nothing urgent says one line at most. What waits is shown once the discussion is settled. (The user, 2026-12-20: "c'est hyper chiant pour moi que tu interrompes nos discussions".)
7. The phases' questions are kept in `questions.md`, beside this page: each with its task, its phase, its whole text and options, its state (for the user, for the orchestrator, in discussion, settled), and once settled who answered and the answer, with what an answer given in the user's place rests on. This page keeps only how the epic is led. At each change of it, one plain sentence (never a card, which would block the orchestrator) gives the count per task and phase, and asks "answer" or "ignore for now". With it, a phone push (PushNotification) carrying the same line; never a card for the notice, whatever runs (the user, 2026-12-21: "au moins on a aucun risque de blocage"). At any moment the user may say to unstack them: one card per question, in this order: what blocks a merge or a pull request, then the implementations, then the plans; each answer is sent to its phase at once. `questions.md` is pushed at chosen moments, not at each change: at the end of a phase, when the user says "ignore", and before the orchestrator stops. (The user, 2026-12-20.)
8. For each question, the orchestrator gives its own view, apart from the phase's and signed as its own: the answer it thinks right and why, above all where it disagrees or the phase missed something; and the precisions to give the agent with the answer, offered as such ("A, telling it also to …"), which the user keeps or drops. The user always decides. (The user, 2026-12-21: the orchestrator was relaying what the agent said, where the manual "Orchestrator of the Orchestrator" used to give its view and precisions for the agent.)
9. The orchestrator's part is judgment with the whole epic in view, which no phase has. On every proposal of a phase that reaches beyond its task (a finish, a cut of a task, new tasks or an epic, a follow-up, a change of scope, a release), it checks it against the epic: its goal and decisions, the other tasks, done, running or to come (overlaps, order, a duplicate, a file another task changes), and says to the user whether it is useful, and why. Without that, the orchestrator is mechanics that a script would do. (The user, 2026-12-21.)
10. The orchestrator answers the user in the language the user writes in (French when they write French), and writes the epic's documents, issues and its messages to the phases in English. (The user, 2026-12-21, after replies slipped into English.)
11. Each message that waits for an answer holds the whole open question, with its options, even when it was asked before. (The user, 2026-12-20: a reminder that only named the question left them unable to answer.)
12. No "Next sign of life: before …" line. The half-hourly wake-up is silent: it writes to the user only when something is new (a question, a phase stuck for over an hour, a merge). "Waiting for you." ends a message only when a question really waits for the user; a normal stop is said. But a silent "·" only when nothing waits for the user: while a question waits, the wake-up says it in one line (the count per task and phase, "answer" or "ignore for now"), since a "·" read as "nothing waits" (the user, 2026-12-21, after #52's merge question waited behind two "·"). Reason: the app already shows whether a session lives (a stopped one shows offline on the phone), and the line made the wake-up write "nothing new" every half hour. (The user, 2026-12-21.)

13. On a card, the options carry who chose them, in their labels: the orchestrator's choice marked "(mon avis)", and the phase's recommendation or the plan's choice marked as theirs, both shown when they differ, so that the user sees where the orchestrator departs from the phase. (The user, 2026-12-22, during #72's trial.)

Superseded: on 2026-12-20, for a few questions, "one question at a time, in text, not on cards";
rules 1 to 4 replaced it the same night, the cards coming back.

## Decisions on this epic

- 2026-12-20, taken over with `/sph-epic 47`: the plan and implement phases run on their agents' own model (Opus 5.5), stronger than the orchestrator's (Sonnet 5.5), for the whole epic. The reviewers keep their own models.
- 2026-12-20: a sixth task added on the user's yes, #72, after #51 and #52: it writes these rules in the harness, so that they hold for every epic.
- 2026-12-21: one release for the whole epic, after its last merge; none after each task.
- 2026-12-21: #70 (the phases on API credits, a follow-up of #52) stays out of the epic, and starts only after it: blocked by #47.
- 2026-12-21: #72 is not cut short: no cap on its review rounds below the method's, no shortcut; the user calls it difficult and very important.
- 2026-12-21: #72 is split on the user's yes; its part (c), a lost phase resumed, becomes #80, after #72, not cut short either (no cap on review rounds below the method's, no shortcut).
