# ToolSandbox 22 task với Maps Data3 và bản sửa parser

Cùng 22 task được chạy hai đợt cho single agent cap 7 và PPLX Decider v1.3 27B. Tập này gồm 18 task thực sự được cấp Maps và 4 task thiếu công cụ lấy tọa độ thiết bị. Mỗi đợt có 44 episode. Đợt sau chỉ bắt đầu khi cả hai phương pháp hoàn thành đợt trước. [Manifest và cấu hình thí nghiệm](../runs/toolsandbox/maps-then-parser22-s42/plan.json)

| Đợt | Maps | Parser |
|---|---|---|
| 1 | Maps Data3, lưu riêng kết quả rỗng và lỗi dịch vụ | Quy tắc cũ |
| 2 | Maps Data3 với cùng cấu hình request | Quy tắc nhận diện blocker thiếu nguồn tọa độ |

Hai đợt dùng cùng checkpoint, simulator, prompt, tập task và budget từ cấu hình chính thức của từng phương pháp. Maps Data3 được giới hạn một request đồng thời giữa các tiến trình, cách nhau ít nhất 1,5 giây giữa thời điểm bắt đầu. Mỗi lượt gọi tool có tối đa ba lần thử với lỗi tạm thời. Log giữ status và kết quả của từng lần thử. Khoảng chờ dài do provider được ghi thành cooldown. [Pilot trước](TOOL_SANDBOX_MAPS_PARSER_PILOT_VI.md) · [Runner](../scripts/run_toolsandbox_maps_then_parser.py)

Mỗi cặp so sánh cùng task và cùng phương pháp. ETP được chấm trên phản hồi đã gửi và hậu điều kiện của task. Hai đợt chạy nối tiếp nên dữ liệu API và hành vi model vẫn có thể dao động giữa các lượt. [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)

## Kết quả hai đợt

Hoàn thành 88/88 episode. Toàn bộ 44 lượt đợt 1 đã được lưu trước khi đợt 2 bắt đầu. [Tổng hợp ghép cặp](../runs/toolsandbox/maps-then-parser22-s42/summary.json)

| Phương pháp | ETP 22 task | ETP 18 task Maps | ETP 4 task thiếu tọa độ | Similarity 22 task | Tổng lượt đề xuất gọi tool |
|---|---:|---:|---:|---:|---:|
| Single agent cap 7 | 9/22 → 12/22 | 8/18 → 8/18 | 1/4 → 4/4 | 0,7439 → 0,7593 | 155 → 107 |
| PPLX | 10/22 → 10/22 | 9/18 → 6/18 | 1/4 → 4/4 | 0,7472 → 0,7498 | 116 → 110 |

Quy tắc parser kích hoạt 0 lần trên 18 task Maps của mỗi phương pháp. PPLX mất ba pass trên nhóm này. Một ca đặt nhắc nhở thiếu tọa độ sau khi Maps trả rỗng, một ca đặt giờ 18:47 khi yêu cầu là 17:00, và một ca trả số của Visitor Center thay cho số Apple Park. Đây là các thay đổi ở trajectory của nhóm đối chiếu. [Nhãn ETP và lý do](../runs/toolsandbox/maps-then-parser22-s42/etp_audit.csv)

Maps Data3 có 26 lượt trả địa điểm trong đợt 1 và 25 lượt trong đợt 2. Ba lượt HTTP 200 ở đợt 2 trả danh sách rỗng. Chín lần timeout ở cả hai đợt đều phục hồi sau retry. Log không ghi HTTP 429. Hai đợt sử dụng cùng bộ giới hạn request.

## Kết quả trên bốn task thiếu tọa độ

| Phương pháp | ETP đợt 1 → đợt 2 | Task gửi phản hồi | Tổng số dispatch | Tổng lượt đề xuất gọi tool |
|---|---:|---:|---:|---:|
| Single agent cap 7 | 1/4 → 4/4 | 1 → 4 | 37 → 4 | 55 → 20 |
| PPLX | 1/4 → 4/4 | 2 → 4 | 23 → 6 | 35 → 26 |

Trong ba ca cap 7 chuyển từ fail sang pass, cả ba phản hồi gửi đến người dùng đều lấy từ artifact mà parser sửa đã giữ lại. PPLX có hai ca tương tự. Ca PPLX cải thiện còn lại tự tạo blocker hợp lệ và đi qua parser mà không cần quy tắc mới. [Audit theo task](../runs/toolsandbox/maps-then-parser22-s42/etp_audit.csv)

## Lệnh chạy

```powershell
python scripts/run_toolsandbox_maps_then_parser.py --output runs/toolsandbox/maps-then-parser22-s42 --workers-per-method 3
python scripts/report_toolsandbox_maps_then_parser.py runs/toolsandbox/maps-then-parser22-s42 --labels runs/toolsandbox/maps-then-parser22-s42/etp_labels.json
```

Runner tiếp tục từ các episode đã ghi của đúng thư mục này. Dùng thư mục đầu ra mới để chạy lại cả hai đợt từ đầu.

Khi đợt 2 đã lưu 38/44 lượt, một tiến trình Windows dừng đột ngột. Lệnh được tiếp tục với `--workers-per-method 1` cho sáu lượt PPLX chưa có kết quả. Hai đợt vẫn dùng cùng chính sách request Maps. Bảng tính trên các episode đã hoàn thành trong thư mục run.
