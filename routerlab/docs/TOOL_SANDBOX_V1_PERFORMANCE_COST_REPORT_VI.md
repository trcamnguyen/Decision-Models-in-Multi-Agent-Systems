# Đánh đổi giữa chất lượng và chi phí trên ToolSandbox v1

Trên cùng 129 task, **PPLX Decider V1.3 27B** đạt 61 end-task pass với chi phí model 0,1922 USD, thấp hơn 55,6% so với single agent đạt 60 pass. **Gemini Decision 1** đạt 70 pass, tăng 10 task với chi phí chỉ cao hơn 2,4%. **Gemini 3.8 Flash** đạt số pass cao nhất là 72, với chi phí gấp 2,54 lần single agent.

## Phạm vi và cách đọc

Báo cáo dùng harness v1, seed 42, với cùng 129 task cho 14 phương pháp. End-task pass (ETP) là chỉ số chính, chấm theo hậu điều kiện, phản hồi thực sự gửi tới người dùng và minefield. Similarity và milestone similarity lấy từ evaluator gốc. Chi phí model tính cho toàn bộ 129 task, gồm executor, router và user simulator có ghi phí. Phí RapidAPI nằm ngoài phạm vi tính. Rubric ETP được chốt sau khi chạy bộ 129 mẫu, vì vậy phần nhận xét mô tả những kết quả đã quan sát trên tập này. [Rubric](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md) · [Bảng kết quả v1](../runs/freeze-ts-20261214-timing/runs/router129/toolsandbox_results_129.md)

## Kết quả

| Phương pháp | End-task pass | Δ pass vs single | Similarity | Milestone similarity | Chi phí model (USD) | Δ chi phí vs single |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Single agent** | **60/129 (46,5%)** | — | 0,6583 | 0,8134 | 0,4324 | — |
| Gemini 3.8 Flash | 72/129 (55,8%) | +12 | 0,6663 | 0,8214 | 1,1002 | +154,4% |
| DeepSeek | 71/129 (55,0%) | +11 | 0,6776 | 0,8482 | 0,4858 | +12,3% |
| Gemini Decision 1 | 70/129 (54,3%) | +10 | 0,6785 | 0,8413 | 0,4427 | +2,4% |
| PPLX Decider V1.3 27B | 61/129 (47,3%) | +1 | 0,6200 | 0,7905 | 0,1922 | −55,6% |
| Baseten Mammoth 1 | 61/129 (47,3%) | +1 | 0,6162 | 0,7790 | 0,2986 | −31,0% |
| GPT-6 Luna (JSON) | 60/129 (46,5%) | 0 | 0,6449 | 0,8077 | 0,4359 | +0,8% |
| Qwen4 35B A3B | 59/129 (45,7%) | −1 | 0,6217 | 0,7923 | 0,3196 | −26,1% |
| Jev 1.14 | 59/129 (45,7%) | −1 | 0,6373 | 0,7691 | 0,3753 | −13,2% |
| Clef 2 | 58/129 (45,0%) | −2 | 0,5672 | 0,7454 | 0,4907 | +13,5% |
| Liquid d1.3 Ultra | 55/129 (42,6%) | −5 | 0,5967 | 0,7518 | 0,2261 | −47,7% |
| GPT-6 Luna Decisions | 55/129 (42,6%) | −5 | 0,5934 | 0,7639 | 0,4373 | +1,1% |
| Jev 1.13 | 52/129 (40,3%) | −8 | 0,6096 | 0,7337 | 0,4525 | +4,6% |
| Drex v1.5 | 49/129 (38,0%) | −11 | 0,5831 | 0,7149 | 0,3357 | −22,4% |

[Điểm, chi phí và trace của từng task](../runs/freeze-ts-20261214-timing/runs/router129/toolsandbox_results_129_audit.json)

## Nhận xét về đánh đổi

**Khi ưu tiên tiết kiệm, PPLX có chi phí thấp nhất.** PPLX tốn khoảng **0,00315 USD trên mỗi ca pass quan sát được**, tính tổng chi phí của cả ca pass lẫn fail chia cho 61 ca pass. Single agent tốn 0,00721 USD theo cùng cách tính. Tổng ETP gần nhau nhưng hiệu quả theo nhóm khác nhau. PPLX đạt **34/51** ca thay đổi trạng thái so với **28/51** của single agent, còn tra cứu giảm từ **28/50 xuống 26/50** và thiếu thông tin giảm từ **4/28 xuống 1/28**. Baseten Mammoth 1 cũng đạt 61 pass và tiết kiệm 31,0%, với chi phí cao hơn PPLX khoảng 0,1064 USD trên toàn bộ run.

**Khi ưu tiên tăng ETP với ngân sách gần baseline, Gemini Decision 1 cân bằng nhất trong các run đã đo.** Chi thêm khoảng **0,0102 USD** cho cả 129 task đi cùng **10 ca pass tăng ròng**. Lợi ích đến từ thay đổi trạng thái (**35/51** so với **28/51**) và tra cứu (**34/50** so với **28/50**). Ở nhóm thiếu thông tin, Gemini Decision 1 pass **1/28**, thấp hơn **4/28** của single agent. DeepSeek có thêm một ca pass so với Gemini Decision 1 và milestone similarity cao nhất (0,8482), với chênh lệch chi phí khoảng **0,0431 USD**.

**Phần chi phí tăng ở đầu bảng đem lại ít ca pass bổ sung.** Xét đồng thời ETP cao và chi phí thấp, bốn điểm đánh đổi quan sát được là **PPLX → Gemini Decision 1 → DeepSeek → Gemini 3.8 Flash**. Từ PPLX lên Gemini Decision 1, chi thêm 0,2505 USD đi cùng 9 ca pass tăng ròng. Từ DeepSeek lên Gemini 3.8 Flash, chi thêm **0,6145 USD** đi cùng **1 ca pass tăng ròng**. Gemini 3.8 Flash phù hợp với mục tiêu lấy ETP quan sát cao nhất, còn mức chi thêm khó biện minh nếu chỉ tính số task hoàn thành trên tập này.

**Tool call giảm rõ ở tất cả cấu hình dynamic routing, trong khi chi phí tiền phụ thuộc router.** Các router dùng trung bình **4,89–6,88 tool call/task**, so với **11,02** ở single agent. Số lượt gọi executor lại tăng từ **2,05** lên **3,47–7,37 lượt/task**. Chỉ **6/13 router** rẻ hơn single agent. Liquid tiết kiệm 47,7% nhưng mất 5 ca pass, Drex tiết kiệm 22,4% nhưng mất 11 ca, còn Clef 2 và Jev 1.13 vừa tốn hơn vừa pass ít hơn. Số tool call giúp giải thích mức sử dụng tài nguyên, còn chi phí cần đọc từ tổng phí model thực tế. [Chi tiết tool call, token và thời gian](../runs/freeze-ts-20261214-timing/runs/router129/toolsandbox_results_129.md)

Thời gian chỉ nên dùng để bổ sung bối cảnh vì bảng v1 có cả mốc ước tính từ thời điểm ghi file và thời gian đo trực tiếp. Chẳng hạn, Gemini 3.8 Flash đo được **39,78 giây/task**, còn **47,6 giây/task** của Gemini Decision 1 là số ước tính. [Cơ sở tính thời gian](../runs/freeze-ts-20261214-timing/runs/router129/toolsandbox_results_129_audit.json)

## Kết luận

Trên ToolSandbox v1, giá trị của dynamic routing phụ thuộc vào lựa chọn router và loại task. **PPLX** cho thấy có thể giảm mạnh chi phí với tổng ETP gần single agent. **Gemini Decision 1** cho thấy có thể tăng số task hoàn thành với mức chi thêm nhỏ. Cả hai hưởng lợi ở nhóm thay đổi trạng thái và vẫn hụt so với single agent ở nhóm thiếu thông tin. Vì vậy, khi báo cáo đánh đổi, nên trình bày **ETP, chi phí toàn run và kết quả theo nhóm task** cùng nhau.
