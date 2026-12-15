# Kế hoạch triển khai ALFWorld pilot 40

## Mục tiêu và cấu hình đóng băng cho pilot

- Hai policy `single` và `jev` chạy trên cùng 40 game `valid_seen` từ `json_2.1.1`, seed 42, phân tầng theo sáu task type. Đây là tập phát triển pilot, không phải kiểm định unseen.
- `AlfredTWEnv`, batch 1, một trajectory mỗi game; E=50 lệnh môi trường, K=5 lệnh tuần tự mỗi lượt act, R=16 dispatch JEV, 900 giây mỗi game. Không tái sử dụng state giữa game hoặc reset khi đổi role.
- Worker cho bốn role và single: cùng `qwen/qwen3.5-9b` qua OpenRouter, `reasoning.enabled=false`, cùng cấu hình suy diễn. Router JEV chọn trong `{explorer, operator, subgoal_planner, grounding_diagnostician, STOP}`. Các role analyze không gọi môi trường; single không gọi router.
- `won` chỉ trong private log và scoring; router và worker chỉ thấy goal, observation, inventory, admissible commands (worker), hành động/feedback công khai, budget và ledger có provenance. Lệnh không thuộc admissible list bị từ chối trước `env.step`.

## Các bước

1. **Dataset/runtime:** census gamefile, kiểm tra root/version; tạo manifest 40 game có path tương đối + SHA256 và phân tầng task type; adapter reset đúng một game, phân biệt `done`/`won`, đóng runtime sau episode.
2. **Pool/controller:** role cards cố định, state và renderer hữu hạn, mask cơ học, K hành động tuần tự theo observation mới; ghi invalid, lặp, no-op, termination và lỗi model. Mọi hành động đi qua cùng validator và env adapter.
3. **Decision:** dùng typed decision adapter JEV hiện có, năm lựa chọn với thứ tự ổn định; mask không khả dụng được cung cấp trong state, lựa chọn bị mask là lỗi routing, không âm thầm thay bằng role khác. Single dùng cùng backbone và env budget.
4. **Run storage:** metadata config/source/manifest hash, từng decision/model request/action, public trace và private evaluation tách biệt; resume chỉ khi config và manifest khớp.
5. **Acceptance:** test fake env về rò rỉ `won`, invalid action, K/R/E, terminal, resume; smoke runtime thật và endpoint cho worker/JEV; chỉ chạy 40+40 sau khi cả hai preflight thành công. Kết quả gồm paired success theo game, success theo task type, env steps, model calls, tokens, latency, lỗi hạ tầng.

## Điều kiện hạ tầng cần kiểm chứng

Pilot thực cần `alfworld`/`textworld`, game data chính thức và các credential/endpoint cho Qwen3-8B và JEV. Thiếu một thành phần thì runner dừng ở preflight và không tạo số liệu thành công giả. Bất kỳ thay đổi prompt/budget/provider sau smoke đều phải tạo run mới cho cả hai policy.

## Trạng thái 14/12/2026

Đã viết adapter, runner, JEV 5-choice, cấu hình single/JEV, lựa chọn manifest 40 và báo cáo paired; tám test offline qua. Chưa có pilot thực tại workspace Windows: `ALFWORLD_DATA` unset, thiếu `alfworld/textworld`, WSL bị từ chối. Người dùng sẽ chạy lệnh trong `ALFWORLD_RUN_GUIDE_VI.md` trên Linux. Kết quả pilot và preflight live đang chờ; không có số success thực để báo cáo.

**Bổ sung sau lỗi cài Windows:** Có `Dockerfile.alfworld` và hướng dẫn PowerShell chạy Linux container trên Docker Desktop; native Windows/Python 3.13 vẫn không phải runtime hỗ trợ. Docker daemon chưa chạy tại lần kiểm tra nên image chưa được build/smoke thực trên máy này.

**Bổ sung sau build lỗi:** lần build đầu dừng tại pip với `Bus error` và Docker RPC EOF; ổ C: chỉ còn khoảng 0,53 GiB. Dockerfile đã đổi sang dependency tối thiểu của ALFWorld + OpenAI API và hướng dẫn chuyển disk image Docker sang D:. Chưa có build thành công/smoke thật sau thay đổi này.
