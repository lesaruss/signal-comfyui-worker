# Signal ComfyUI worker

Custom RunPod Serverless ComfyUI worker for LESARUSS Geekfon manga panel generation.

## What this builds

A Docker image that extends `runpod/worker-comfyui:5.8.5-base` with everything
needed to render Shamanic Resin panels with character consistency:

- **IllustriousXL v1.0** checkpoint (manga-optimized SDXL, ~6.9 GB)
- **IPAdapter Plus SDXL** model (~850 MB)
- **CLIP-ViT-H-14 laion2B** image encoder (~2.5 GB, required by IPAdapter)
- **cubiq/ComfyUI_IPAdapter_plus** custom node

Final image size: approximately 18 GB.

## Deploying to RunPod

1. Push to GitHub. The `build-and-push.yml` workflow builds and publishes the
   image to GitHub Container Registry at `ghcr.io/<owner>/<repo>:latest`.
2. In the RunPod Serverless endpoint config (endpoint ID `g2p3qyozw3fg4u`),
   update the Container Image field to the GHCR URL above.
3. First worker cold start pulls the 18 GB image (30 to 90 seconds depending
   on RunPod host network). After that, the image is cached per host and
   Flashboot gives 2 to 5 second warm starts.

## Request shape

Based on runpod-workers/worker-comfyui v5 API:

```json
{
  "input": {
    "workflow": { ... ComfyUI workflow JSON from UI "Save (API Format)" ... },
    "images": [
      { "name": "aoi-hero.png", "image": "data:image/png;base64,..." }
    ]
  }
}
```

Response (when S3 is not configured, which is our case):

```json
{
  "id": "sync-uuid",
  "status": "COMPLETED",
  "output": {
    "images": [
      { "filename": "ComfyUI_00001_.png", "type": "base64", "data": "..." }
    ]
  }
}
```

## Open tasks

- Write the ComfyUI workflow JSON template for Shamanic Resin panels
  (CheckpointLoaderSimple, IPAdapterAdvanced, KSampler, SaveImage).
- Write the production agent driver that reads
  `ROSTER/Roster/Shamanic Resin/Chapter 01 - story_plan.json`, assembles
  per-panel payloads, POSTs to the endpoint, saves PNGs back to
  `ROSTER/Roster/Shamanic Resin/Panels/`.
