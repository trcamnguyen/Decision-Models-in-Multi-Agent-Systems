# Pilot bàn giao bằng chứng trên ToolSandbox

PPLX Decider v1.3 27B với bàn giao bằng chứng đạt **14/30 end-task pass với 0,04014 USD**, so với **13/30 với 0,11904 USD** của single agent. Cấu hình mới giảm **66,3% chi phí mô hình** và tăng ròng một ca pass. So với chính PPLX trên v1, bản mới thêm ba ca pass và giảm **19,7% chi phí**.

## Thiết kế và điều kiện đánh giá

- Chọn trước 30 task từ tập 129 đã có, seed 42, với 10 task thay đổi trạng thái, 10 task tra cứu và 10 task thiếu thông tin. Tập có các biến thể gần nhau, chẳng hạn hai yêu cầu quy đổi tiền. [Manifest pilot](../manifests/toolsandbox_handoff_pilot30_s42.json)
- Các cấu hình dùng cùng Qwen 3.5 9B cho executor, cùng cấu hình user simulator và tối đa 16 tool call/task. Dynamic routing chọn một role hoặc `STOP` mỗi step, tối đa 12 executor step và 7 tool call/dispatch. Single agent tiếp tục dùng toàn bộ công cụ được scenario cho phép và có thể sử dụng ngân sách tool còn lại trong một dispatch.
- Bản mới bật `evidence_handoff` trên outcome contract v3. Router và executor thấy các lần thử tool gần nhất, ID bằng chứng và nội dung phản hồi đang chờ nếu còn hiệu lực. Specialist có thể đề xuất xác nhận khi bằng chứng đủ. Clarifier chỉ được đưa phản hồi terminal về tool thiếu khi tên tool hợp lệ và tool đó vắng mặt ở mọi role. Router vẫn chọn `STOP` hoặc gọi role tiếp theo.
- Biến thể `direct_clarification` cho phép specialist được chọn tự hỏi người dùng nếu thiếu tham số. Câu trả lời đi vào hội thoại chung trước bước routing kế tiếp.
- Chấm end-task pass bằng rubric đã chốt, kiểm tra hậu điều kiện, câu trả lời đã gửi và minefield theo từng task. Ngưỡng thực dụng được ghi trước khi chạy là tăng ít nhất 3 pass với chi phí tối đa 110% baseline, hoặc giảm ít nhất 25% chi phí với tối đa một pass bị mất. [Rubric](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · [Audit theo task](../runs/freeze-ts-handoff-pilot30-20261215/analysis/results.json)

## Kết quả ghép cặp trên 30 task

| Cấu hình | End-task pass | Đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Executor step TB | Tool call TB | Chi phí mô hình |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single agent | **13/30** | 5/10 | **8/10** | 0/10 | 0,5354 | 2,87 | 12,17 | 0,11904 USD |
| Gemini Decision 1 v1 | 11/30 | 4/10 | 7/10 | 0/10 | 0,5450 | 4,97 | 4,67 | 0,07990 USD |
| Gemini Decision 1 + bàn giao bằng chứng | 12/30 | 5/10 | 7/10 | 0/10 | 0,5542 | 3,60 | 4,03 | 0,07086 USD |
| Gemini Decision 1 + bàn giao + hỏi trực tiếp | 12/30 | 5/10 | 7/10 | 0/10 | 0,6170 | 2,03 | 4,13 | 0,05753 USD |
| PPLX Decider v1 | 11/30 | 5/10 | 6/10 | 0/10 | 0,5036 | 3,97 | 5,67 | 0,04998 USD |
| PPLX Decider + bàn giao bằng chứng | **14/30** | **6/10** | 7/10 | **1/10** | **0,6428** | 2,50 | 4,20 | **0,04014 USD** |

Chi phí cộng phí router, executor và user simulator ghi nhận trong trace. Phiên PPLX dùng checkpoint `perplexity/pplx-decider-v1.3:free` với phí router ghi nhận bằng 0 USD. Các yêu cầu bị gián đoạn trước checkpoint nằm ngoài chi phí này. Sau khi một số worker thiếu bộ nhớ, các lượt chạy tiếp tục từ checkpoint với số worker đồng thời thấp hơn. Shard Gemini bị HTTP 400 đã hoàn thành sau khi thử lại trên cùng endpoint. Single agent nhận lỗi giới hạn tốc độ ở một số lần quy đổi lặp và vẫn trả được cả hai kết quả. Bản Gemini hỏi trực tiếp gặp một lần timeout khi tra vị trí cây cầu, sau đó trả đúng tọa độ cầu và bỏ sót khoảng cách.

## Đọc trace

- **PPLX bản mới thêm ba pass và mất hai so với single agent.** Ba ca thêm là trả số điện thoại Homer S, tạo đúng lời nhắc sau khi hỏi giờ và nêu đúng rằng công cụ thời tiết vắng mặt. Hai ca mất là tính khoảng cách tới Golden Gate Bridge và xác định Cupertino.
- **Tiết kiệm xuất hiện cả ở những task làm được.** Nhóm thiếu thông tin đóng góp khoảng 60% tổng khoản tiết kiệm của PPLX bản mới. Tính riêng 20 task thay đổi trạng thái và tra cứu, chi phí giảm 52,8%. Trên 11 task cả PPLX bản mới và single agent cùng pass, chi phí giảm 59,7%.
- **Hai trong 14 ca PPLX pass dùng nhiều hơn một role.** Ca lời nhắc bàn giao giờ từ clarifier sang transactional executor. Ca ngày lễ dùng world-information retriever và device-state recovery specialist để khôi phục Wi-Fi. Ca Homer S kết thúc sau một lần gọi personal-context retriever.
- **Với Gemini, bàn giao đạt 12/30 so với 11/30 của v1.** Bàn giao giảm 11,3% chi phí so với v1. Cho specialist hỏi trực tiếp giữ số pass ở 12/30 và giảm thêm 18,8% chi phí. Cả ba cấu hình Gemini đạt 0/10 ở nhóm thiếu thông tin.

Đây là kết quả thăm dò trên tập cân bằng 30 task. Bản mới đạt tiêu chí thực dụng về chi phí. Kết quả dùng để chọn cấu hình cho một đợt xác nhận trên tập khác. So sánh v1 với bản mới đo tác động chung của outcome contract, bàn giao và hướng dẫn định tuyến.

## Chạy lại cấu hình được chọn

Chạy từ thư mục `routerlab` với môi trường Python và API đã cấu hình. [Cấu hình PPLX](../configs/toolsandbox/handoff_pilot30_pplx13.yaml)

```powershell
python -m routerlab.cli toolsandbox run --config configs/toolsandbox/handoff_pilot30_pplx13.yaml --run-id pilot30-pplx13-handoff-s42
```
