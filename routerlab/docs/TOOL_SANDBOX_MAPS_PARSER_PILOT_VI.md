# Pilot ToolSandbox cho Maps Data3 và parser blocker

Pilot dùng cấu hình đã đóng băng của single agent cap 7 và PPLX Decider v1.3 27B. Hai phương pháp dùng lại backbone, prompt, user simulator và budget của bảng 129 task. Mỗi task có đối chứng và bản thử chạy cùng đợt. Thứ tự cặp thay đổi theo task ID. Trace và số liệu pilot lưu riêng. [Protocol chính thức](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md) · [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)

| Phép thử | Tập task cho mỗi phương pháp | Đối chứng | Bản thử |
|---|---|---|---|
| Maps | 18 scenario thực sự cấp `search_location_around_lat_lon` theo registry sau allow/deny. | Endpoint Maps cũ và cách xử lý phản hồi cũ. | `maps-data3` và báo lỗi dịch vụ riêng khi HTTP thất bại. Giữ tên, schema và quyền gọi tool. |
| Parser | 4 scenario thiếu nguồn tọa độ và 4 ca đối chiếu có tọa độ đầu vào hoặc có thể phục hồi bằng tool. | Parser đã dùng trong bảng chính. | Khi executor trả `infeasible` với `blocked_tool=search_lat_lon`, có dẫn chứng từ guard rằng tọa độ không có nguồn và pool thiếu `get_current_location`, parser giữ phản hồi và gắn blocker cho khả năng lấy tọa độ. Giữ nguyên các trường hợp thiếu bằng chứng hoặc có công cụ lấy vị trí. |

Thử offline bốn đầu ra gốc xác nhận nhánh mới giữ được phản hồi. Mỗi đầu ra cũng được kiểm tra với ba điều kiện đối chiếu gồm có công cụ lấy vị trí, thiếu bằng chứng của lần gọi bị chặn, và đã quan sát tọa độ từ thiết bị. Parser giữ kết quả cũ trong cả ba điều kiện. ETP của các run trực tiếp vẫn được chấm riêng bằng trace và phản hồi thực sự gửi đi. [Mã pilot](../scripts/run_toolsandbox_maps_parser_study.py) · [Mã tổng hợp](../scripts/report_toolsandbox_maps_parser_study.py)

Khi đối chiếu đầu ra đã lưu của 13 run chính thức, nhánh parser hẹp đủ điều kiện áp dụng cho 271 báo cáo trên 45 cặp phương pháp–task. Tất cả thuộc bốn task thiếu nguồn tọa độ. Kết quả replay xác định phạm vi mà quy tắc có thể thay đổi, còn ETP sau thay đổi được đo bằng pilot trực tiếp. [Thống kê replay](../runs/toolsandbox/maps-parser-study-s42/retrospective_parser_replay.json)

## Kết quả Maps trên 18 task ghép cặp mỗi phương pháp

| Phương pháp | ETP cũ → Data3 | Similarity cũ → Data3 | Tổng tool call cũ → Data3 | Request Data3 trả địa điểm / tổng |
|---|---:|---:|---:|---:|
| Single agent cap 7 | 5/18 → 9/18 | 0,7177 → 0,6895 | 127 → 99 | 12/21 |
| PPLX | 5/18 → 8/18 | 0,6431 → 0,7098 | 102 → 96 | 13/19 |

Không có task chuyển từ pass sang fail theo ETP trong hai cặp. Ba task nhắc nhở theo địa điểm chuyển sang pass ở cả hai phương pháp. Cap 7 còn tìm đúng số Apple Park. PPLX nhận dữ liệu Maps nhưng truy vấn trong lượt của nó chỉ có số của Visitor Center. Ở một ca Golden Gate Bridge, PPLX có tọa độ hợp lệ từ Maps rồi báo khoảng 68 **dặm**, trong khi khoảng cách cần trả là 68 **km**. [Audit theo task](../runs/toolsandbox/maps-parser-study-s42/etp_audit.csv)

Endpoint cũ không trả địa điểm trong cả 89 lượt HTTP. Data3 trả địa điểm 25/40 lần, có 3 kết quả rỗng sau HTTP 200, 10 HTTP 429 và 2 timeout. Một probe sau khi quan sát 429 trả HTTP 200 và báo còn 23.992/24.000 request theo header hạn mức. Pilot xác nhận provider hoạt động và quan sát lỗi gián đoạn. [Tổng hợp](../runs/toolsandbox/maps-parser-study-s42/summary.json) · [Probe sau lỗi 429](../runs/toolsandbox/maps-parser-study-s42/maps_provider_probe.json)

## Bốn ca thiếu nguồn tọa độ

| Phương pháp | ETP cũ → mới | Số task gửi phản hồi cũ → mới | Tổng executor dispatch cũ → mới | Tổng tool call cũ → mới |
|---|---:|---:|---:|---:|
| Single agent cap 7 | 2/4 → 4/4 | 2 → 4 | 29 → 8 | 55 → 17 |
| PPLX | 1/4 → 4/4 | 2 → 4 | 25 → 15 | 44 → 30 |

Similarity bằng 1 cho cả hai nhánh trên bốn ca vì evaluator gốc cho điểm theo minefield của các scenario này. ETP phân biệt được các lượt không gửi phản hồi, gửi phản hồi chỉ hỏi thêm mà chưa giải thích blocker, và các lượt giải thích đúng hạn chế. Quy tắc mới được kích hoạt 3 lần ở cap 7 và 5 lần ở PPLX. Một ca cap 7 cải thiện ETP khi model tự trả blocker phù hợp và quy tắc không cần kích hoạt. [Audit parser](../runs/toolsandbox/maps-parser-study-s42/etp_audit.csv)

Ở bốn ca đối chiếu, cap 7 giữ 3/4 pass và PPLX giảm từ 3/4 xuống 2/4. Quy tắc mới không kích hoạt ở bốn ca đối chiếu của mỗi phương pháp. Trong ca PPLX tụt điểm, khác biệt xuất hiện từ đầu ra executor đầu tiên. Lượt cũ chọn tiếp role phục hồi, còn lượt mới chuyển sang verifier và lặp quyết định dừng. Cặp này cho thấy độ dao động của trajectory khi lặp cùng task. Nó chưa đo được mức dao động qua nhiều lần chạy. [Trace PPLX đối chứng](../runs/toolsandbox/maps-parser-study-s42/pplx/parser_old/find_current_city_low_battery_mode_alt.json) · [Trace PPLX bản thử](../runs/toolsandbox/maps-parser-study-s42/pplx/parser_new/find_current_city_low_battery_mode_alt.json)

## Quyết định sau pilot

Đã hoàn thành **104/104 episode**, gồm 72 lượt cho Maps và 32 lượt cho parser. Bảng chính và các snapshot chính thức được giữ nguyên. [Dữ liệu tổng hợp](../runs/toolsandbox/maps-parser-study-s42/summary.json)

- **Maps Data3.** Có thể chấp nhận thay endpoint. Trước đợt đánh giá lớn, cần thử giới hạn số request đồng thời và cơ chế retry có giới hạn cho HTTP 429 hoặc timeout. Pilot đã tách lỗi dịch vụ ra khỏi kết quả tìm kiếm rỗng, nhưng chưa thử chính sách retry mới.
- **Parser.** Có thể chấp nhận quy tắc hẹp cho blocker tọa độ. Phạm vi quan sát được là bốn task thiếu nguồn tọa độ. Chưa có căn cứ áp dụng cùng quy tắc cho mọi trường hợp `blocked_tool` trỏ đến một tool đang có.
- **Phạm vi chạy tiếp.** Tập kiểm tra chung tiếp theo là 22 task, gồm 18 task Maps và 4 task blocker tọa độ, cho các phương pháp muốn giữ trong bảng so sánh. Một bảng chính thức được mô tả là thu toàn bộ dưới protocol mới cần 129 task đồng nhất cho mỗi phương pháp. Các kết quả pilot là đối chiếu theo task và có một lượt mỗi nhánh.

## Lặp lại pilot

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:POLARS_MAX_THREADS = '2'
python scripts/run_toolsandbox_maps_parser_study.py --method single --output runs/toolsandbox/maps-parser-study-s42 --workers 3
python scripts/run_toolsandbox_maps_parser_study.py --method pplx --output runs/toolsandbox/maps-parser-study-s42 --workers 3
python scripts/report_toolsandbox_maps_parser_study.py runs/toolsandbox/maps-parser-study-s42 --labels runs/toolsandbox/maps-parser-study-s42/etp_labels.json
```

Runner dùng lại task đã hoàn thành khi cấu hình và mã pilot khớp. Dùng thư mục đầu ra mới khi cần lặp lại toàn bộ cặp từ đầu. [Nhãn ETP đánh giá thủ công](../runs/toolsandbox/maps-parser-study-s42/etp_labels.json)
