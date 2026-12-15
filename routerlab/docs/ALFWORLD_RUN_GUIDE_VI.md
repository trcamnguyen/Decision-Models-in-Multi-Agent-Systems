# Chạy ALFWorld pilot 40

**TextWorld chạy trong Linux container, còn PowerShell, code và log vẫn ở Windows.** TextWorld chưa hỗ trợ Windows native. Docker Desktop đã có CLI trên máy này nhưng daemon Linux chưa chạy tại lần kiểm tra gần nhất. Mở Docker Desktop, chọn **Linux containers**, chờ `docker info` thành công. Docker Desktop có thể yêu cầu bật WSL 2/virtualization và khởi động lại Windows. Dùng cùng phiên bản `json_2.1.1` cho hai policy. `valid_seen` pilot là dev, không dùng để tuyên bố generalization sang `valid_unseen`.

## Windows PowerShell + Docker Desktop (khuyến nghị)

**Worker pilot hiện dùng `qwen/qwen3.5-9b` qua OpenRouter** ở `https://openrouter.ai/api/v1`, cùng backbone cho single và bốn role. Thêm một dòng `OPENROUTER_API_KEY=<key-của-bạn>` vào `.env` trong `routerlab` (không commit hoặc chia sẻ key). JEV dùng cùng key để gọi Decisions API riêng. Cấu hình gửi `reasoning.enabled=false`; preflight chỉ kiểm tra key/manifest, nên smoke một game cho mỗi policy để xác nhận endpoint và cách provider xử lý tham số này.

Nếu build image bằng `-t routerlab-alfworld` thì tag là `:latest`; hãy thay `routerlab-alfworld:py312` bằng `routerlab-alfworld:latest` trong các lệnh dưới đây. Trước tiên thử `docker run --rm routerlab-alfworld:latest python -c "import binascii,zlib,yaml,alfworld,textworld; print('runtime ok')"` vì bước import lúc build có thể đã được lấy từ cache.

Chạy trong PowerShell tại checkout này. Nếu build dừng bằng `Bus error`/Docker engine EOF, kiểm tra dung lượng ổ C:; lần kiểm tra sau lỗi này C: chỉ còn khoảng 0,53 GiB. Trong Docker Desktop vào **Settings → Resources → Advanced → Disk image location**, chuyển sang ổ D: bằng giao diện rồi Apply; không di chuyển file VHDX bằng File Explorer. Đảm bảo Docker Desktop khởi động lại và `docker info` thành công trước khi build lại. Image chỉ cài dependency cần cho ALFWorld và API remote, không cài torch/transformers/evalplus/laya của những domain khác.

`routerlab/.env` được mount vào container để CLI nạp credential; dữ liệu game lưu trong Docker volume `routerlab-alfworld-data`, còn manifest/log ở `routerlab/manifests` và `routerlab/runs` trên Windows. Không đưa `.env` vào image.

```powershell
Set-Location D:\SideProject\ChatDev\routerlab
docker info
docker build --progress=plain -f Dockerfile.alfworld -t routerlab-alfworld:py312 .

$codeMount = "type=bind,source=$((Resolve-Path .).Path),target=/workspace"
$dataMount = 'type=volume,source=routerlab-alfworld-data,target=/data'
function Invoke-ALFWorld {
    docker run --rm --mount $codeMount --mount $dataMount `
        --env ALFWORLD_DATA=/data --workdir /workspace `
        routerlab-alfworld:py312 @args
    if ($LASTEXITCODE -ne 0) { throw "Container command failed: $LASTEXITCODE" }
}

Invoke-ALFWorld alfworld-download --data-dir /data
Invoke-ALFWorld python -m routerlab.cli alfworld manifest --data-root /data --output manifests/alfworld_pilot40_valid_seen_s42.json --seed 42
Invoke-ALFWorld python -m routerlab.cli alfworld preflight --config configs/alfworld/pilot40_single.yaml
Invoke-ALFWorld python -m routerlab.cli alfworld preflight --config configs/alfworld/pilot40_jev.yaml
Invoke-ALFWorld python -m routerlab.cli alfworld run --config configs/alfworld/pilot40_single.yaml --run-id smoke-single-v2 --limit 1
Invoke-ALFWorld python -m routerlab.cli alfworld run --config configs/alfworld/pilot40_jev.yaml --run-id smoke-jev-v2 --limit 1
Invoke-ALFWorld python -m routerlab.cli alfworld run --config configs/alfworld/pilot40_single.yaml --run-id pilot40-single-s42
Invoke-ALFWorld python -m routerlab.cli alfworld run --config configs/alfworld/pilot40_jev.yaml --run-id pilot40-jev-s42
Invoke-ALFWorld python -m routerlab.cli alfworld compare --single runs/alfworld/pilot40_single_qwen35_9b/pilot40-single-s42 --jev runs/alfworld/pilot40_jev_qwen35_9b/pilot40-jev-s42 --output runs/alfworld/pilot40_paired_comparison.json
```

**Sau bản sửa vòng lặp single:** run `smoke-single` cũ có 973 lần `yield` lặp ở cùng trạng thái (900 giây, 990 model calls, 11 environment steps). View của single từng hiển thị `dispatch_left: 0` dù không có router; bản mới ẩn trường đó, prompt single yêu cầu action và kết thúc sau một `yield` bất ngờ. Không resume hoặc ghi đè run cũ. Với mã được bind mount ở `/workspace`, chạy smoke mới bằng `--run-id smoke-single-v2 --limit 1` và `--run-id smoke-jev-v2 --limit 1` trước pilot. Lỗi model/context giờ không được tính thành `won=false` hợp lệ trong paired report.

Nếu `docker info` báo lỗi `dockerDesktopLinuxEngine`, Docker Desktop chưa khởi động hoặc chưa ở chế độ Linux containers. Lệnh `pip install -e '.[alfworld]'` trong PowerShell Windows sẽ tiếp tục lỗi ở build `jericho`; không dùng `--no-deps` để bỏ qua vì runtime TextWorld sẽ thiếu dependency. Mỗi lần chạy lại cùng `--run-id` cần dùng `--resume` nếu log trước đó hợp lệ, hoặc chọn run ID mới.

### Khi container báo `/lib/x86_64-linux-gnu/libz.so.1: file too short`

Đây là thư viện Linux bị cắt cụt trong image/storage, xảy ra trước khi CLI chạy. Đầu tiên kiểm tra base và image ALFWorld riêng; không tải lại dữ liệu game và không xóa Docker volume:

```powershell
docker run --rm python:3.12-slim python -c "import binascii,zlib; print('base ok')"
docker run --rm routerlab-alfworld:py312 python -c "import binascii,zlib,yaml; print('pilot image ok')"
```

Nếu base **ok** nhưng pilot image lỗi, Dockerfile đã bổ sung import self-test. Xây lại mọi layer sau khi xác nhận ổ chứa Docker còn dung lượng:

```powershell
docker build --pull --no-cache --progress=plain -f Dockerfile.alfworld -t routerlab-alfworld:py312 .
docker run --rm routerlab-alfworld:py312 python -c "import binascii,zlib,yaml; print('pilot image ok')"
```

Nếu **base cũng lỗi**, chẳng hạn `libc.so.6: invalid ELF header`, đóng/mở lại Docker Desktop, kiểm tra Disk image location trên ổ đủ trống, rồi chỉ xóa hai image liên quan và kéo lại base. Những lệnh dưới đây không xóa named volume hay dữ liệu trong bind mount. Nếu `docker image rm` báo image đang được dùng, dừng để kiểm tra container liên quan; không thêm `--force`:

```powershell
docker image rm routerlab-alfworld:py312
docker image rm python:3.12-slim
docker pull python:3.12-slim
docker run --rm python:3.12-slim python -c "import binascii,zlib; print('base ok')"
```

Chỉ khi base `ok`, chạy lại `docker build --pull --no-cache --progress=plain -f Dockerfile.alfworld -t routerlab-alfworld:py312 .` rồi thử `docker run --rm routerlab-alfworld:py312 python -c "import binascii,zlib,yaml; print('pilot image ok')"`. Nếu base vẫn có `invalid ELF header` sau khi kéo lại: restart Docker Desktop, xác nhận Disk image location trên ổ còn chỗ và thử base một lần nữa. Sau đó kiểm kê các tài nguyên cần giữ bằng `docker volume ls`, `docker ps -a`, `docker image ls`. Nếu vẫn lỗi, sao lưu volume/image hoặc toàn bộ disk image Docker trước khi cân nhắc **Troubleshoot → Clean up data**; reset disk image xóa dữ liệu Docker local, gồm cả các volume liên quan. Không dùng `docker system prune --volumes` để sửa thử vì volume `routerlab-alfworld-data` có thể chứa game đã tải. Đừng tiếp tục download/manifest ALFWorld khi base chưa import được Python.

## Linux/Colab trực tiếp

Trên Linux chạy Python 3.12; đồng bộ code đã chỉnh từ workspace này sang checkout Linux trước khi chạy.

```bash
sudo apt update
sudo apt install -y build-essential libffi-dev python3-dev curl git
conda create -n alfworld-router python=3.12 -y
conda activate alfworld-router
# Nếu không có conda: python3.12 -m venv .venv-alfworld && source .venv-alfworld/bin/activate
cd routerlab
printf 'setuptools<81\n' > /tmp/alfworld-build-constraints.txt
PIP_CONSTRAINT=/tmp/alfworld-build-constraints.txt python -m pip install -e '.[alfworld]'
export ALFWORLD_DATA=/absolute/path/to/alfworld/data
alfworld-download --data-dir "$ALFWORLD_DATA"
export OPENROUTER_API_KEY='<token>'
python -m routerlab.cli alfworld manifest --data-root "$ALFWORLD_DATA" --output manifests/alfworld_pilot40_valid_seen_s42.json --seed 42
python -m routerlab.cli alfworld preflight --config configs/alfworld/pilot40_single.yaml
python -m routerlab.cli alfworld preflight --config configs/alfworld/pilot40_jev.yaml
python -m routerlab.cli alfworld run --config configs/alfworld/pilot40_single.yaml --run-id smoke-single --limit 1
python -m routerlab.cli alfworld run --config configs/alfworld/pilot40_jev.yaml --run-id smoke-jev --limit 1
python -m routerlab.cli alfworld run --config configs/alfworld/pilot40_single.yaml --run-id pilot40-single-s42
python -m routerlab.cli alfworld run --config configs/alfworld/pilot40_jev.yaml --run-id pilot40-jev-s42
python -m routerlab.cli alfworld compare --single runs/alfworld/pilot40_single_qwen35_9b/pilot40-single-s42 --jev runs/alfworld/pilot40_jev_qwen35_9b/pilot40-jev-s42 --output runs/alfworld/pilot40_paired_comparison.json
```

`alfworld-download` là lệnh lấy dữ liệu của package chính thức; đặt `ALFWORLD_DATA` trỏ tới thư mục chứa `json_2.1.1`. Manifest chỉ được tạo từ gamefile thật có `solvable=true` và `traj_data.json`, mỗi game có SHA256. Nếu model endpoint đòi served model ID hoặc cách tắt thinking khác, sửa **cả hai** config và chạy lại cả hai từ run ID mới. Không tính game lỗi setup/model là thất bại của agent. Xem `episodes.jsonl`, `private_eval.jsonl` và `metrics.json` trong thư mục run; không đưa `private_eval.jsonl` vào prompt/router.
