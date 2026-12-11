# Ember — thermal embedding

Ember is a thermal sense pack on [fusion-embedding-2](https://huggingface.co/EximiusLabs/fusion-embedding-2-2b-preview).
Same frozen base, one extra modality. It attaches a small thermal adapter pack to the
FE2 decoder and encodes thermal-infrared images and their captions into a shared,
L2-normalized space (the raw LLM hidden dim). Thermal encodes run with the pack gate
open; captions run with the gate closed, exactly as trained, so the base stays untouched
for everything else.

[![Deploy on RunPod](https://api.runpod.io/badge/Eximius-Labs/ember)](https://www.runpod.io/console/hub/Eximius-Labs/ember)

## What you get

- Thermal image embeddings from `EximiusLabs/fusion-embedding-2-ember`.
- Caption embeddings in the same space, so text queries retrieve thermal frames and back.
- OpenAI-shaped responses.

## Call examples

Embed a thermal image (http url, data URI, or raw base64):

```json
{ "input": { "thermal": "https://example.com/frame.png" } }
```

Embed a caption (a single string, or a list):

```json
{ "input": { "text": "a person crossing a dark road" } }
```

Response:

```json
{
  "object": "list",
  "model": "EximiusLabs/fusion-embedding-2-ember",
  "dim": 2048,
  "data": [ { "object": "embedding", "index": 0, "embedding": [ 0.01, -0.02, "..." ] } ]
}
```

Cosine similarity between a thermal vector and a caption vector scores the match; both are
already L2-normalized, so a dot product is the cosine.
