# NAIRA AI — WORLD MODEL, INNER STATE & SENSOR FUSION

> Core extension for making NAIRA a context-aware companion. Read this together with the Master Specification and Perception/Autonomy Specification.

## 1. Core architecture

```text
SENSORS
  ↓
SENSOR FUSION
  ↓
WORLD MODEL
  ↓
INNER / USER STATE
  ↓
ATTENTION
  ↓
AGENT
  ↓
BEHAVIOR
  ↓
VOICE + AVATAR
```

Do not collapse these layers into one prompt or one Python script.

## 2. Sensor Fusion

Possible signals:
- active window/process
- screen capture
- microphone/VAD/STT
- keyboard/mouse activity
- system/application events
- game adapters
- optional camera
- user input
- tool results

An observation is not automatically a fact.

```json
{
  "source": "window",
  "type": "active_application",
  "value": {"application": "Roblox", "window_title": "UMA Racing"},
  "confidence": 0.98,
  "timestamp": "..."
}
```

Combine signals before making stronger inferences. For example:

```text
Roblox process active
+ Roblox window focused
+ user input
+ screen indicates race
= high-confidence gaming context
```

## 3. World Model

World Model is NAIRA's current best representation of what is happening.

```json
{
  "user": {"activity": "gaming", "confidence": 0.93},
  "environment": {"application": "Roblox", "window": "UMA Racing"},
  "game": {"name": "UMA Racing", "state": "race", "confidence": 0.88}
}
```

Every inferred value should be distinguishable as:

```text
OBSERVED
INFERRED
UNKNOWN
```

Never invent unknown values.

World Model also tracks transitions:

```text
VS Code → Roblox → race started → position changed → player overtaken
```

Transitions feed the Event Detector.

## 4. Confidence

Important inferences carry confidence:

```text
activity = gaming       0.96
game = UMA Racing       0.88
position = 2            0.62
```

Low-confidence observations must not trigger strong claims.

## 5. Inner State

Emotion tags are not the entire internal state.

```json
{
  "mood": "playful",
  "energy": 0.78,
  "curiosity": 0.81,
  "confidence": 0.74,
  "social_energy": 0.67,
  "attention": 0.82,
  "frustration": 0.08,
  "warmth": 0.71
}
```

Inner State influences behavior, intensity, timing, voice delivery, and avatar behavior. It does not replace the Personality Bible.

## 6. User State

User State is temporary inference, not a diagnosis.

```json
{
  "activity": "coding",
  "appears_frustrated": 0.72,
  "energy_estimate": 0.42,
  "engagement": 0.76
}
```

Use uncertainty-aware fields such as `appears_frustrated`.

## 7. Behavior State

Separate behavior mode from emotion:

```text
OBSERVING
CONVERSING
PLAYING
HELPING
TEASING
CARING
EXCITED
IDLE
FOCUSED_USER
```

Examples:

```text
FOCUSED_USER → higher interruption threshold
PLAYING → playful reactions more likely
CARING → teasing threshold lower
```

Personality remains the identity layer.

## 8. Attention as a resource

NAIRA must be able to observe without speaking.

Possible decisions:

```text
ignore
observe
remember
micro_react
speak
ask
act
```

Starting heuristic:

```text
speak_score =
    event_importance
  × event_confidence
  × user_relevance
  × contextual_fit
  × personality_fit
  × attention_availability
  × cooldown_factor
```

This is configurable, not a rigid formula.

## 9. Companion presence

Presence does not mean constant speech.

```text
No important event → silent / idle avatar
Interesting event   → small expression
Important event     → micro-reaction
Very important      → spoken reaction
User speaks         → full conversational response
```

## 10. Micro-reactions

Optional short reactions:

```text
"eh" / "hah?" / "anjir..." / "lah" / "oh..." / "wkwk"
```

They must be short, contextual, personality-consistent, and cooldown-limited.

## 11. Episodic experience memory

Important episodes may be stored separately from factual memory.

```json
{
  "episode_id": "ep_001",
  "context": "gaming",
  "activity": "UMA Racing",
  "events": ["player_overtaken", "player_lost"],
  "user_reaction": "frustrated",
  "naira_reaction": "playful"
}
```

Use episodes for relevant callbacks, not every observation.

## 12. Model routing

Do not make the main LLM perform every task.

```text
MODEL ROUTER
├── Fast model   → filtering/classification
├── Main model   → conversation/reasoning/tools
└── Vision model → difficult visual understanding
```

Ollama is the local inference gateway. Keep an abstract provider interface:

```python
class LLMProvider:
    async def generate(...): ...
    async def generate_structured(...): ...
    async def tool_call(...): ...
```

Possible implementations:

```text
OllamaProvider
CloudProvider (optional)
MockProvider
```

## 13. Voice delivery

```text
LLM response → emotion → inner state → speech style → TTS
```

Speech style can expose:

```json
{
  "energy": 0.82,
  "speed": 1.05,
  "pitch": 1.08,
  "pause_density": 0.31
}
```

Actual parameters depend on the TTS engine.

## 14. Natural timing

NAIRA may choose:

```text
instant
short_pause
thinking_pause
micro_reaction
silent
```

Do not add arbitrary long delays.

## 15. Failure behavior

If vision fails, fall back to window/process/user input.

If TTS fails, use text-only mode.

If perception confidence is low, prefer waiting over confident hallucination.

## 16. Privacy and control

Expose:

```text
screen awareness: ON/OFF
microphone: ON/OFF
camera: ON/OFF
autonomy: ON/OFF
```

Camera is opt-in. Screen capture must be stoppable and must not be permanently recorded by default.

## 17. Definition of done

The core is successful when:
- multiple sensors can be combined;
- World Model stores current context;
- observations have confidence;
- observed/inferred/unknown are distinguishable;
- transitions create useful events;
- Inner State changes gradually;
- NAIRA can remain silent;
- NAIRA can micro-react;
- NAIRA can proactively speak;
- relevant episodes can be recalled;
- model routing avoids unnecessary expensive inference;
- failures degrade gracefully.
