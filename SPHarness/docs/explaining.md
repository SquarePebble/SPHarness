# Explaining a question on request

Read this when the user's answer to a question is a doubt. The agents
that ask the user (the planners, the implement agents and the session
that leads a phase) apply it to any question they ask: an intake
question, a `discuss` batch, an alignment question, a code-review
decision, a follow-up filing question, a routine question too.

## The trigger

A request to explain is a free answer that is a doubt, in any words or
language: "explain", "not clear", "why?", "?", or the same in the
user's language — not only the word the question's line names. It may
be about one question or several questions of a batch.

## What to do

1. Keep the clear answers: record them as usual. A free answer that
   mixes both ("not clear for the second, otherwise the first option")
   gets both: the clear part is recorded, the doubt is explained.
2. For each unclear question, explain it and each of its options in the
   conversation, always, and well enough to decide from it alone:
   - where the decision sits (in the story, the code or the review);
   - one concrete case walked step by step (input → what happens →
     result);
   - what each option changes in it;
   - with the real names from the code and a small text diagram.

   Do not send the same options again without that. In a session that has
   a tool that publishes a page, end the explanation on one line that says
   that an interactive page of it can be asked for; in any other, offer no
   page.
3. Only when the user asks for the page, in any words, build it, beside
   the explanation of point 2: a self-contained interactive HTML page,
   with a diagram of the parts, a step-through of the case, a toggle
   between the options; inline CSS and JS, no network. Write it to
   `.sph/explain/<prefix>-<N>-<slug>.html` (gitignored). When the session
   has a tool that publishes a page, publish it and give its link;
   otherwise give its path, and say that it opens on the computer. For a
   question of a led phase that the leading session asks, that session
   offers the page and publishes it.
4. Then ask only those questions again, with their options, in the form
   the prompt gives them (the alignment check keeps its own: no
   recommended label, the plan's choice marked on its option).
