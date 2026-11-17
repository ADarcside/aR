# HP Omen setup (RTX 5050, WSL2 Ubuntu 24.04)

Do the steps in order. Each block is copy-paste. Stop at step 7 and check the output.
Time: about 45-60 min, mostly downloads plus one 10-15 min compile.

Keep everything inside Ubuntu's home folder (`~`), not under `/mnt/c`. Files under /mnt/c are about 10x slower.
Never install an NVIDIA driver inside Ubuntu. The Windows driver (592.27) already covers WSL.

## 1. Give WSL more swap (PowerShell)
Ubuntu only has 11 GB of RAM. Extra swap stops training from crashing when memory runs short.
```powershell
notepad $env:USERPROFILE\.wslconfig
```
Paste these 2 lines, save, then close Notepad:
```
[wsl2]
swap=24GB
```
Then:
```powershell
wsl --shutdown
```
Open the Ubuntu tab again. `free -g` should now show a Swap line of about 24.

## 2. Basic tools (Ubuntu)
```bash
sudo apt update && sudo apt install -y build-essential git curl wget
```

## 3. CUDA 12.8 compiler (Ubuntu, WSL package with no driver)
```bash
cd ~ && wget https://developer.download.nvidia.com/compute/cuda/repos/wsl-ubuntu/x86_64/cuda-keyring_1.1-1_all.deb
sudo dpkg -i cuda-keyring_1.1-1_all.deb && sudo apt update
sudo apt install -y cuda-toolkit-12-8
```

## 4. micromamba plus the tools environment (same as the lab PC)
```bash
mkdir -p ~/bin
curl -sSL -o ~/bin/micromamba https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-linux-64
chmod +x ~/bin/micromamba
export MAMBA_ROOT_PREFIX=~/mamba
# CONDA_OVERRIDE_CUDA: in WSL micromamba cannot see the driver, so it would pick the CPU-only COLMAP
CONDA_OVERRIDE_CUDA=13.1 ~/bin/micromamba create -y -n tools -c conda-forge \
  python=3.10 "colmap=4.1.1=cuda_130*" "libopenimageio=3.1" ffmpeg ninja opencv numpy numba \
  jsonschema=4.23.0 pyyaml pytest "nodejs>=22.12" uv
```

## 5. One script that switches everything on
```bash
cat > ~/omen_env.sh <<'SH'
export MAMBA_ROOT_PREFIX=~/mamba
export CUDA_HOME=/usr/local/cuda-12.8
export PATH=$CUDA_HOME/bin:~/mamba/envs/tools/bin:~/bin:$PATH:$HOME/aR/notebooks/ns-env/bin
export LD_LIBRARY_PATH=$CUDA_HOME/lib64:/usr/lib/wsl/lib:$LD_LIBRARY_PATH
export TORCH_CUDA_ARCH_LIST="12.0"          # 12.0 = RTX 50xx (Blackwell)
export TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1   # newer PyTorch blocks Nerfstudio 1.1.5 checkpoints without this
export MAX_JOBS=4                           # compile with 4 jobs so 11 GB RAM is enough
SH
echo 'source ~/omen_env.sh' >> ~/.bashrc
source ~/omen_env.sh
```

## 6. Clone aR and build the Nerfstudio environment
PyTorch 2.7.1 is the first version made for CUDA 12.8 and RTX 50xx. The lab PC's 2.1.2 cannot run on this card.
```bash
cd ~ && git clone https://github.com/ADarcside/aR.git && cd aR
uv venv notebooks/ns-env --python 3.10
uv pip install --python notebooks/ns-env/bin/python \
  torch==2.7.1 torchvision==0.22.1 --index-url https://download.pytorch.org/whl/cu128
uv pip install --python notebooks/ns-env/bin/python \
  nerfstudio==1.1.5 "numpy<2" ninja \
  torch==2.7.1 torchvision==0.22.1 --extra-index-url https://download.pytorch.org/whl/cu128
```
The torch pins are repeated in the second command so that Nerfstudio cannot swap PyTorch for an older build.

## 7. Checks
```bash
nvcc --version | tail -2
colmap -h | head -2
notebooks/ns-env/bin/python -c "import torch;print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0), torch.cuda.get_device_capability(0))"
notebooks/ns-env/bin/python -c "import gsplat;from gsplat.cuda._backend import _C;print('gsplat', gsplat.__version__, 'OK' if _C is not None else 'NOT COMPILED')"
```
What it should print: `release 12.8`, a COLMAP 4.x line, `2.7.1+cu128 True NVIDIA GeForce RTX 5050 ... (12, 0)`, and `gsplat 1.4.0 OK`.
The gsplat line compiles the first time, which takes 10-15 min with no output. If it fails, keep the last 30 lines of output for debugging.

## Next (after the checks pass)
Run the pipeline with `--config pipeline/config/omen.yaml` (8 GB profile). Smoke-test with the table video first, then a full room.
