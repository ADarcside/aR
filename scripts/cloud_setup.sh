#!/usr/bin/env bash
# ==============================================================================
# Namma Space: Cloud GPU Environment Setup Script (Phase 3)
# Supported environments: Google Colab (T4), RunPod (Ubuntu 22.04 with CUDA 11.8 / 12.1)
# Note: DO NOT run locally on Windows or non-GPU development machines.
# All unverified commands/flags are commented with # [U].
# ==============================================================================
set -euo pipefail

echo "=========================================================="
echo "      NAMMA SPACE CLOUD GPU SETUP (COLAB / RUNPOD)        "
echo "=========================================================="

# 1. Verify NVIDIA GPU
if ! command -v nvidia-smi &> /dev/null; then
    echo "ERROR: nvidia-smi not found. This script requires an NVIDIA GPU runtime."
    exit 1
fi

echo "[1/5] Detected GPU:"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader

# 2. Install System Dependencies (COLMAP & FFmpeg)
echo "[2/5] Installing COLMAP and FFmpeg via apt..."
export DEBIAN_FRONTEND=noninteractive
# [U] Unverified apt package availability across different cloud images
apt-get update -y
# [U] Unverified apt package set for Colab/RunPod base images
apt-get install -y colmap ffmpeg ninja-build libopenblas-dev

# 3. Create or Configure Python 3.10 Training Environment
echo "[3/5] Setting up Python environment..."
PYTHON_BIN="python3"
if command -v python3.10 &> /dev/null; then
    PYTHON_BIN="python3.10"
fi
echo "Using Python binary: $($PYTHON_BIN --version)"

# 4. Install PyTorch with CUDA support (Nerfstudio 1.1.5 compatibility)
echo "[4/5] Installing PyTorch with CUDA..."
# [U] Unverified pip upgrade on base system
$PYTHON_BIN -m pip install --upgrade pip setuptools wheel
# [U] PyTorch 2.1.2 + cu118 wheel availability
$PYTHON_BIN -m pip install torch==2.1.2+cu118 torchvision==0.16.2+cu118 --extra-index-url https://download.pytorch.org/whl/cu118

# 5. Install Nerfstudio 1.1.5 (GSplat 1.4.0)
echo "[5/5] Installing Nerfstudio 1.1.5..."
# [U] Nerfstudio 1.1.5 installation wheel / build dependencies
$PYTHON_BIN -m pip install nerfstudio==1.1.5

# Verify Installation
echo "=========================================================="
echo "               VERIFICATION OF INSTALLED TOOLS            "
echo "=========================================================="
$PYTHON_BIN -c "import torch; print(f'PyTorch {torch.__version__}, CUDA available: {torch.cuda.is_available()}')"
colmap -h | head -n 3 || echo "COLMAP install check failed"
ns-train --help | head -n 5 || echo "ns-train install check failed"

echo "Cloud setup complete!"
