# Signal ComfyUI worker for LESARUSS Geekfon manga pipeline.
# Base: official RunPod worker-comfyui (bare, no models, no custom nodes).
# Adds: IllustriousXL v1.0 + IPAdapter Plus SDXL + CLIP-ViT-H-14 + IPAdapter Plus custom node.

FROM runpod/worker-comfyui:5.8.5-base

# Install IPAdapter Plus custom node
RUN cd /comfyui/custom_nodes \
    && git clone --depth 1 https://github.com/cubiq/ComfyUI_IPAdapter_plus.git \
    && cd ComfyUI_IPAdapter_plus \
    && (pip install --no-cache-dir -r requirements.txt 2>/dev/null || true)

# Create model directories
RUN mkdir -p /comfyui/models/checkpoints \
             /comfyui/models/ipadapter \
             /comfyui/models/clip_vision

# IllustriousXL v1.0 checkpoint (~6.9 GB)
RUN wget --progress=dot:giga -O /comfyui/models/checkpoints/IllustriousXL-v1.0.safetensors \
    "https://huggingface.co/OnomaAIResearch/Illustrious-XL-v1.0/resolve/main/Illustrious-XL-v1.0.safetensors?download=true"

# IPAdapter Plus SDXL model (~850 MB)
RUN wget --progress=dot:giga -O /comfyui/models/ipadapter/ip-adapter-plus_sdxl_vit-h.safetensors \
    "https://huggingface.co/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors?download=true"

# CLIP-ViT-H-14 image encoder (~2.5 GB) — required by IPAdapter
RUN wget --progress=dot:giga -O /comfyui/models/clip_vision/CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors \
    "https://huggingface.co/h94/IP-Adapter/resolve/main/models/image_encoder/model.safetensors?download=true"

# Sanity check — if any model is missing, the build fails here rather than at runtime
RUN test -s /comfyui/models/checkpoints/IllustriousXL-v1.0.safetensors \
    && test -s /comfyui/models/ipadapter/ip-adapter-plus_sdxl_vit-h.safetensors \
    && test -s /comfyui/models/clip_vision/CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors \
    && echo "All three models present."
