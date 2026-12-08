# LLM Extraction Evaluation Record

Use this form only with manually annotated CV and job-description examples.
The annotated records are the reference labels; neither Gemini self-evaluation
nor its own confidence statements are ground truth. Keep the Full Stack Python
Developer and ML Engineer samples separate, and record the dataset version and
annotation reviewer before calculating metrics.

## Run metadata

| Field | Value |
| --- | --- |
| Evaluation date | Not evaluated yet |
| Dataset version / checksum | Not supplied |
| Annotator(s) | Not supplied |
| Gemini model | Read from `GEMINI_MODEL` at run time |
| Pipeline mode | Shadow only |
| Number of annotated CV/JD pairs | Not evaluated yet |

## Metrics to calculate

| Measure | Definition | Result |
| --- | --- | --- |
| Skill precision | Correctly extracted canonical skill mentions divided by all extracted canonical skill mentions | Not evaluated yet |
| Skill recall | Correctly extracted canonical skill mentions divided by all annotated canonical skill mentions | Not evaluated yet |
| Skill F1 | Harmonic mean of skill precision and recall | Not evaluated yet |
| Requirement classification agreement | Exact Required / Preferred / Contextual/Uncertain agreement for aligned skill mentions | Not evaluated yet |
| Evidence-section accuracy | Correct section category divided by annotated resume skill occurrences with a known section | Not evaluated yet |
| Evidence excerpt validity | Accepted excerpts that exactly match their submitted source text and contain the validated occurrence | Not evaluated yet |
| Unsupported extraction rate | Extracted records rejected or quarantined for unsupported source text, offsets, section provenance, or canonical mapping divided by all model records | Not evaluated yet |

Report each metric separately for each job scenario and for CV versus JD
extraction where applicable. Include raw confusion counts and the number of
excluded/ambiguous annotations alongside percentages. Do not combine the two
role fixtures into a single headline score unless the aggregation method is
documented.

## Interpretation

No accuracy, precision, recall, F1, competence, or hiring-outcome claim is
available until a human-annotated dataset has been created and evaluated. The
LLM shadow report is diagnostic only and does not affect official assessment
categories or coverage.
