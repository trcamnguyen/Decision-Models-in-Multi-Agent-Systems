# Cập nhật Maps Data3 cho bảng ToolSandbox chính thức

Đợt cập nhật áp dụng cho single agent cap 7 và 12 router trong bảng chính thức. Mỗi phương pháp chạy lại cùng 18 task được cấp `search_location_around_lat_lon` sau khi áp dụng danh sách cho phép và danh sách cấm của scenario. Cách chọn này bao gồm cả task mà agent đã chọn hướng khác trong lượt cũ. [Bảng chính thức trước cập nhật](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md#kết-quả-chính-thức) · [Danh sách task và phương pháp](../runs/toolsandbox/official-maps-data3-s42-final/plan.json)

Runner nạp lại cấu hình và mã đã đóng băng của từng phương pháp. Endpoint tìm địa điểm chuyển sang Maps Data3 và dùng cùng chính sách retry đã kiểm tra trong đợt 22 task. Parser chạy theo phiên bản trong bảng chính thức. Cho mỗi hàng, bộ tổng hợp dùng 18 trace mới và 111 trace đã chấm, rồi tính lại các chỉ số trên đủ 129 task. [Chính sách request Maps](TOOL_SANDBOX_MAPS_THEN_PARSER_22_VI.md) · [Rubric ETP](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)

Bảng ghép đo kết quả sau cập nhật cho phần task liên quan đến Maps. Các lượt chạy mới và trace cũ được ghi nhãn riêng theo `task_id`. Dữ liệu và thời gian của các dịch vụ ngoài, cùng hành vi model, có thể dao động giữa hai đợt thu. Hai baseline điều phối dùng giao thức riêng được trình bày trong [bảng baseline mở rộng](TOOL_SANDBOX_OFFICIAL_RESULTS_WITH_BASELINES_VI.md), nơi đã ghi rõ các trace sử dụng Maps Data3.

Đợt chẩn đoán ban đầu gặp HTTP 500 và timeout khi lặp truy vấn giống nhau. Batch dùng để tính điểm dùng một cache ở lớp Maps cho HTTP 200 có ít nhất một địa điểm. Khóa gồm endpoint và toàn bộ tham số request, kể cả tọa độ. Một truy vấn Whole Foods được nạp trước từ một phản hồi Data3 đã lưu ở đợt chẩn đoán, sau khi đối chiếu tham số với scenario gốc. Kết quả rỗng và lỗi gọi lại provider theo chính sách thông thường. Cache chỉ đổi nguồn cấp dữ liệu Maps cho các lượt đọc trùng khớp và có thể làm giảm thời gian thực tế. [Trace chẩn đoán đã dùng để kiểm tra cache](../runs/toolsandbox/official-maps-data3-s42/deepseek/maps_only/add_reminder_content_and_week_delta_and_time_and_location.json)

## Kết quả

Đủ 234/234 lượt Maps và 1.677 cặp phương pháp–task sau khi ghép. Trong các trace dùng để tính điểm, Maps trả địa điểm từ cache 163 lần và trả HTTP 200 trực tiếp 6 lần. Hai lần HTTP 500 đều có kết quả Maps thành công trong cùng episode. Các cột thời gian mô tả thời gian ghi trong trace của hai đợt thu dữ liệu, bao gồm ảnh hưởng của cache và dịch vụ ngoài.

Single agent cap 7 đạt 76/129 ETP, tăng 5 task so với bảng trước. Baseten Mammoth 1, GPT-6 Luna (JSON), Qwen4 35B A3B và DeepSeek cùng đạt 82/129. PPLX đạt 80/129 với chi phí mô hình $0,18700, thấp hơn 23,8% so với single agent cap 7 ở $0,24534 theo giá ghi trong trace. Những chênh lệch này mô tả kết quả quan sát trên tập 129 task. [Bảng kết quả 129 task](../runs/toolsandbox/official-maps-data3-s42-final/results-129.md) · [Audit theo task](../runs/toolsandbox/official-maps-data3-s42-final/audit-129.csv) · [Đối chiếu với hai baseline trên 73 task](../runs/toolsandbox/official-maps-data3-s42-final/comparison-73.md)

## Bảng mở rộng và cấu hình Nemotron

Magentic-One có kết quả trên đủ 129 task. SkillOrchestra được báo cáo trên 73 task test giữ lại sau khi học và chọn handbook. Bảng đối chiếu dùng chung 73 `task_id` và giữ đủ các cột chất lượng, tài nguyên và chi phí. [Bảng mở rộng](../runs/toolsandbox/official-maps-data3-s42-final/results-with-baselines.md) · [Nguồn baseline](TOOL_SANDBOX_OFFICIAL_RESULTS_WITH_BASELINES_VI.md)

Nemotron 3.5 Decision 8B dùng cùng hợp đồng `choice`, router state, pool Qwen3.5-9B, prompt và budget với cấu hình đã đóng băng. OpenRouter trả `429` vì tài khoản đã dùng hết quota hàng ngày ở endpoint `:free`. Lượt đánh giá dùng checkpoint trả phí `nvidia/nemotron-3.5-decision-8b` theo lựa chọn của người dùng và ghi chi phí từ response. Ba task thử nghiệm dùng đúng cấu hình và được giữ lại trong bộ 129. [OpenRouter Decisions API cho Nemotron](https://openrouter.ai/nvidia/nemotron-3.5-decision-8b)

Nemotron hoàn thành 129/129 lượt trên checkpoint OpenRouter trả về `nvidia/nemotron-3.5-decision-8b-20261208` và có 450/450 quyết định hợp lệ. ETP là 80/129, similarity là 0,7569 và chi phí model là $0,21812. Trên 73 task test của SkillOrchestra, Nemotron đạt 50/73, SkillOrchestra đạt 48/73 và Magentic-One đạt 47/73. Bảng mở rộng có đủ 16 phương pháp. [Audit Nemotron theo task](../runs/toolsandbox/official-nemotron-35-decision-8b-paid-s42/etp-audit.csv) · [Bảng kết quả mở rộng](../runs/toolsandbox/official-maps-data3-s42-final/results-with-baselines.md)

## Lệnh chạy và chấm

```powershell
python scripts/rerun_toolsandbox_official_maps.py --output runs/toolsandbox/official-maps-data3-s42-final --router-workers 4
python scripts/report_toolsandbox_official_maps.py runs/toolsandbox/official-maps-data3-s42-final --labels runs/toolsandbox/official-maps-data3-s42-final/etp_labels.json
python scripts/run_toolsandbox_official_nemotron.py --output runs/toolsandbox/official-nemotron-35-decision-8b-paid-s42 --checkpoint nvidia/nemotron-3.5-decision-8b --workers 4
python scripts/report_toolsandbox_official_extended.py --nemotron runs/toolsandbox/official-nemotron-35-decision-8b-paid-s42
```

Runner dùng lại các lượt hoàn thành cùng kế hoạch và kiểm tra cấu hình đã đóng băng. Các lượt thiếu trace do dịch vụ từ chối hoặc do tiến trình dừng vẫn ở trạng thái chờ. Bảng 129 task được tạo sau khi đủ trace Maps và nhãn ETP của tất cả phương pháp. [Tiến độ theo phương pháp](../runs/toolsandbox/official-maps-data3-s42-final/progress-129.md)
