# Single agent Qwen3.5-9B theo harness gốc ToolSandbox

Baseline này đo Qwen3.5-9B dưới vòng lặp thực thi của paper trên 129 task `0 DT`, seed 42. Đây là đối chiếu với single agent cap 7 của báo cáo chính thức. Hai baseline dùng cùng backbone và cùng các task gốc. [Protocol chính thức](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md) · [Manifest](../manifests/toolsandbox_inventory_s42.json)

## Quyết định thiết kế

| Thành phần | Nguồn và cách áp dụng |
|---|---|
| Agent và prompt | **ToolSandbox.** Giữ `OpenAIAPIAgent.respond` và system prompt ngắn trong `base_scenarios`. Agent tự gọi tool, hỏi lại hoặc trả lời qua message bus. Lịch sử được lọc theo quyền nhìn của role. Harness không thêm state tóm tắt, bàn giao thao tác hay hướng dẫn hoàn thành theo từng task. |
| User simulator | **ToolSandbox.** Giữ `OpenAIAPIUser.respond` và thiết lập goal, knowledge boundary, few-shot dành riêng cho user. User được cấp tool `end_conversation` của upstream. **Thay đổi** model của cả agent và user thành Qwen3.5-9B qua OpenRouter. Paper dùng GPT-4o cho user. |
| Vòng lặp và budget | **ToolSandbox.** Gọi `Scenario.play_and_evaluate` trực tiếp. Người nhận message cuối tiếp tục xử lý. Giữ ngưỡng rollout mặc định 30 message mới và quyền kết thúc của simulated user. Một lượt có nhiều call có thể thêm nhiều message. Budget 7 tool call mỗi dispatch, 16 mỗi task và 12 dispatch thuộc baseline dự án. |
| Danh sách và thực thi tool | **ToolSandbox.** Dùng danh sách tool của scenario, schema upstream từ khai báo Python, và `ExecutionEnvironment`, kể cả xử lý cuộc gọi song song theo hoán vị để phát hiện phụ thuộc. **Thay đổi** tiếp tục dùng adapter Currency Converter 5 hiện có của project cho endpoint đã ngừng hoạt động. Các API bên ngoài còn lại được gọi như upstream. |
| Nhà cung cấp và tương thích | **Thay đổi.** Wrapper thay phần gọi model. Đặt `temperature=0`, `top_p=1`, yêu cầu tắt thinking, giới hạn mỗi lần sinh 2.048 token cho agent và 512 token cho user. Mã tool call được đổi thành định danh Python an toàn và dùng nhất quán trong hội thoại. Alias Pydantic v1 hỗ trợ import schema upstream với LangChain đang cài. File package upstream không cần chỉnh sửa. |
| Tập task và chấm | **ToolSandbox.** Giữ scenario, world state khởi tạo, Milestone DAG, Minefield và similarity của evaluator. **Thay đổi** chỉ chạy 129 task gốc của manifest, giống bảng chính. Chấm thêm end-task pass theo rubric v1 trên bằng chứng đã lưu. Lỗi output của role được cho similarity 0 theo CLI upstream. Lỗi gọi API model được lưu riêng để chạy lại. |
| Ghi nhận | **Thay đổi.** Lưu trace upstream, hội thoại và sự kiện tool, thời gian, token và chi phí agent/user riêng. Có thể resume theo task và chạy song song giữa các episode, mỗi process giữ execution context độc lập. Token và USD của lượt lỗi bị thay thế nằm ngoài tổng của các episode hoàn thành. |

Nguồn cho các quy tắc rollout, prompt, quyền nhìn và chấm ở §2, §4 và Phụ lục A.3–A.7. Code benchmark được pin tại `c8571d7854316d2e1c5f288e59fe1e34e53f6dd1`. [Paper ToolSandbox](https://arxiv.org/html/2408.04682) · [Code ToolSandbox](https://github.com/apple-aiml-research/ToolSandbox/tree/c8571d7854316d2e1c5f288e59fe1e34e53f6dd1/tool_sandbox) · [Rubric end-task pass](TOOL_SANDBOX_END_TASK_PASS_RUBRIC_V1_VI.md)

## Chạy

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python -m routerlab.toolsandbox.paper_baseline --config configs/toolsandbox/paper_single_qwen35_9b.yaml --output runs/toolsandbox/paper_single_qwen35_9b/full129-paper-qwen35-9b-s42 --workers 4
```

Thêm `--task <task-id>` để chọn ca kiểm tra, có thể lặp đối số. Thêm `--resume` để chạy các task chưa có kết quả theo cùng adapter, config và manifest. `summary.json` ghi số task còn thiếu và tách phần sử dụng model của agent và user simulator. [Cấu hình](../configs/toolsandbox/paper_single_qwen35_9b.yaml) · [Adapter](../src/routerlab/toolsandbox/paper_baseline.py)

Trên máy chạy thử, sáu tiến trình khởi tạo đồng thời làm OpenBLAS thiếu bộ nhớ. Run tiếp tục với bốn tiến trình và một luồng BLAS mỗi tiến trình. Tham số này chỉ điều chỉnh chạy song song giữa các task.

## Kết quả trên 129 task

Run `full129-paper-qwen35-9b-s42` hoàn thành 129/129 task. `end_conversation` dừng 123 task, 5 task chạm giới hạn message và 1 task dừng vì simulator đề xuất tool ngoài quyền của role. Task lỗi output được cho similarity 0 theo quy tắc CLI upstream và fail ETP vì thao tác chưa được thực hiện. [Tổng hợp run](../runs/toolsandbox/paper_single_qwen35_9b/full129-paper-qwen35-9b-s42/summary.json) · [Audit ETP theo task](../runs/toolsandbox/paper_single_qwen35_9b/full129-paper-qwen35-9b-s42/etp_audit.csv)

| Phương pháp | ETP | Thay đổi trạng thái | Tra cứu | Thiếu thông tin | Similarity | Milestone similarity | Tool call TB | Chi phí model | Giây/task |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.5-9B · harness paper | 70/129 (54,3%) | 24/51 | 29/50 | 17/28 | 0,6622 | 0,7242 | 2,74 | $0,08091 | 15,09 |
| Qwen3.5-9B · cap 7 | 71/129 (55,0%) | 29/51 | 38/50 | 4/28 | 0,7033 | 0,8351 | 6,86 | $0,23504 | 15,97 |
| PPLX Decider v1.3 27B · dynamic routing | 76/129 (58,9%) | 32/51 | 39/50 | 5/28 | 0,7236 | 0,8709 | 5,55 | $0,19538 | 14,69 |

Chi phí gồm agent, router nếu có và user simulator, chưa gồm RapidAPI. Ở run theo paper, agent dùng 537.894 token và 0,03898 USD. User simulator dùng 256.090 token và 0,04193 USD. Số lượt đạt similarity bằng 1 là 28. Số lượt đạt milestone similarity bằng 1 là 36. Kết quả ETP giữa hai single agent chỉ lệch một task, nhưng 20 task chỉ pass ở harness paper và 21 task chỉ pass ở cap 7. [Bảng cap 7 và các router](TOOL_SANDBOX_OFFICIAL_PROTOCOL_VI.md) · [Đối chiếu ghép cặp](../runs/toolsandbox/paper_single_qwen35_9b/full129-paper-qwen35-9b-s42/paired_comparison.json)

Trong lúc chạy, probe Maps của upstream nhận HTTP 429 và không có data. 10 task có ít nhất một lần `search_location_around_lat_lon` trả danh sách rỗng. Bảng 129 giữ toàn bộ kết quả đã quan sát. Đối chiếu thêm trên cùng 109 task có manifest không liệt kê tool này, hai single agent đều đạt **67/109 ETP**, còn PPLX đạt **72/109**. Similarity tương ứng là **0,6953**, **0,7327** và **0,7567**. Như vậy mức chênh ETP quan sát giữa hai single agent vẫn nhỏ khi bỏ các task có thể bị ảnh hưởng bởi Maps. [Đối chiếu theo tập task](../runs/toolsandbox/paper_single_qwen35_9b/full129-paper-qwen35-9b-s42/paired_comparison.json)

Kết quả bổ sung làm thay đổi cách diễn giải chi phí. PPLX tiết kiệm chi phí so với single agent cap 7. So với harness paper, PPLX đạt thêm 6 pass và chi phí model bằng khoảng 2,41 lần. Đây là chênh lệch giữa các cấu hình thực thi trong một lượt ghép cặp, trong đó prompt, giao thức kết thúc và ngân sách tương tác khác nhau.
