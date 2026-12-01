# Prompts
All prompts are sent to **Gemma-3-1B** (`google/gemma-3-1b-it`) by `src/extractor.py`. Each document's CIS recommendation titles are split into chunks of 20, and every chunk is sent with each of the three prompts below. The `{requirements}` placeholder is replaced with the chunk.

## zero-shot

```text
You are a security analyst reading the CIS Docker Benchmark.
A key data element (KDE) is the specific configuration item, file, setting, or resource that a security requirement is about (2 to 5 words).
Identify the key data element for each requirement below.
Output format: one line per requirement, exactly
<requirement id> | <key data element>
Do not add any other text.

Requirements:
{requirements: up to 20 CIS recommendation titles, one per line, e.g. '4.1 Ensure that a user for the container has been created'}
```

## few-shot

```text
You are a security analyst reading the CIS Docker Benchmark.
A key data element (KDE) is the specific configuration item, file, setting, or resource that a security requirement is about (2 to 5 words).
Here are examples:

Requirement: 2.2 Ensure the logging level is set to 'info'
Answer: 2.2 | logging level

Requirement: 3.1 Ensure that the docker.service file ownership is set to root:root
Answer: 3.1 | docker.service file ownership

Requirement: 5.10 Ensure that the memory usage for containers is limited
Answer: 5.10 | container memory limit

Now identify the key data element for each requirement below.
Output format: one line per requirement, exactly
<requirement id> | <key data element>
Do not add any other text.

Requirements:
{requirements: up to 20 CIS recommendation titles, one per line, e.g. '4.1 Ensure that a user for the container has been created'}
```

## chain-of-thought

```text
You are a security analyst reading the CIS Docker Benchmark.
A key data element (KDE) is the specific configuration item, file, setting, or resource that a security requirement is about (2 to 5 words).
Think step by step for each requirement:
1. Find what the requirement asks to ensure, restrict, or configure.
2. Find the object of that action (a file, a daemon setting, a container option, an image property).
3. Shorten that object to a 2-5 word noun phrase. That phrase is the KDE.
Example reasoning: '5.10 Ensure that the memory usage for containers is limited' -> the action is 'limit', the object is 'memory usage for containers' -> 5.10 | container memory limit
Reason silently, then write only the final answers.
Output format: one line per requirement, exactly
<requirement id> | <key data element>
Do not add any other text.

Requirements:
{requirements: up to 20 CIS recommendation titles, one per line, e.g. '4.1 Ensure that a user for the container has been created'}
```
