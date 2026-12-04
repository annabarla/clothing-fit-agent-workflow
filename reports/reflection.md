# Reflection

## What did I do, and what did I learn?

I learned to start from a business question rather than simply looking for something to analyse in a dataset. Choosing a field I cared about helped me develop the project. Finding suitable data required reconsidering two earlier datasets, which did not support the automated, reproducible process I wanted. This made me refine the question alongside the data, rather than force an unsuitable dataset into my original idea.

AI enabled an analysis I could not have completed alone, given my current skills and the volume of data. I expected structuring the agents to be the greatest challenge, but recognised an existing workflow pattern. Clear prompts, separate contexts and predefined handoffs were essential: A1 and A2 supplied evidence independently, and A3 synthesised it. With AI-assisted coding, my responsibility was to define and understand those boundaries, rather than assume delegation would be automatic.

Verification and generalisation were harder. Most final cases resulted in abstention, contrary to my expectations. The baseline comparison also meant I could not claim that a more complex workflow was automatically better.

## Why did it go wrong?

I focused verification on A3 because it produced the final decision. Python compared its saved outputs with recorded outcomes for 150 randomly selected test cases. This was computational verification, not another model judge, but its reliability still depended on rules, assumptions and implementation.

I then reviewed eight retrospective diagnostic cards: two correct predictions, four wrong predictions and two abstentions. Selection was random within predefined outcome groups, so this was not a representative performance sample. Part A showed the permitted evidence; Part B revealed A3’s decision; Part C revealed the recorded outcome and machine-scored result. Keeping my earlier assessments made changes in my judgement visible.

In card_06, I initially preferred abstention but accepted “fit” while reviewing A3 with AI assistance. Afterwards, I felt the rationale had been more persuasive than the evidence justified. This does not establish A3 alone as the cause. Incomplete profiles and limited comparisons constrained interpretation, but did not prove every error’s cause. My own judgement could also be mistaken: being cautious did not automatically make me correct.

## What does this imply for relying on the agent next time?

I learned that how I organise the agents’ inputs matters as much as how I check their outputs. Keeping their roles separate helps me understand their decisions, but agreement does not necessarily mean they are correct. If they use the same reviews, their agreement is not an independent confirmation. A convincing explanation cannot replace missing evidence.

Abstention can be reasonable, although frequent abstention limits practical usefulness. Next time, I would plan verification earlier, test code assumptions, compare simpler baselines and examine both relevance and coverage. I would test the trade-off between narrow evidence groups with few comparisons and broader groups that could hide meaningful differences. Configurable software would still need validation on new real data.

I would use AI again because it allowed me to do work I could not manage alone. However, I would ask for clearer explanations of how the evidence supports each decision, rather than accepting a convincing answer without checking it.

---

Anna Barla — 3245261
