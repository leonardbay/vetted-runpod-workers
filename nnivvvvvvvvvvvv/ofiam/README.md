# OFMIA Krea2 Worker

Private RunPod Serverless worker for the Krea2 workflows used by OFMIA.

## What is included

- RunPod's official ComfyUI Serverless worker base.
- The custom nodes required by OFMIA's current Krea2 API workflows.
- Sanitized copies of the API workflows for validation and documentation.
- A startup check that reports missing models and LoRAs clearly.

## What is deliberately not included

- API keys, tokens, credentials or OFMIA user data.
- Model weights or private LoRAs.
- Reference images or generated content.

Those assets must be stored in a private RunPod Network Volume with this layout:

```text
models/
  diffusion_models/krea2_turbo_fp8_scaled.safetensors
  text_encoders/qwen3vl_4b_bf16.safetensors
  vae/krea2RealVae_v10.safetensors
  vae/qwen_image_vae.safetensors
  loras/<your private LoRA files>
```

## Private deployment

1. Create a private GitHub repository and push this folder.
2. In RunPod choose **Serverless → New Endpoint → Deploy from a GitHub repository**.
3. Select the repository and attach the Network Volume containing `models/`.
4. Use a 24 GB GPU initially. Keep active workers at zero to scale to zero.
5. Enable `OFMIA_STRICT_ASSETS` after the model files are uploaded.
6. Copy the resulting Endpoint ID into OFMIA.

## Public Hub publication

Publishing to the RunPod Hub requires a reproducible public asset set and a
real endpoint test. Private character LoRAs must not be redistributed. Create a
separate public preset with redistributable weights before submitting this
repository for RunPod review.

## Request shape

The worker uses the official `worker-comfyui` API and accepts:

```json
{
  "input": {
    "workflow": {},
    "images": [
      {"name": "reference.png", "image": "data:image/png;base64,..."}
    ]
  }
}
```



Build retry: refresh the RunPod worker image after the previous registry cache failure.
