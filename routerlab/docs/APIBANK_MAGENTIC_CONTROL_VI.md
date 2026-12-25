# Magentic-One trên API-Bank ETP-242

## Đối chứng và phạm vi

Đối chứng chính là M4–DeepSeek trên đúng 242 nhiệm vụ, với cùng checkpoint DeepSeek V4.1 Flash 1214 cho quyết định và Qwen3.5-9B cho worker (PrimeIntellect Flex). M4 dùng DeepSeek cả khi review, còn Magentic-One dùng một orchestrator sinh văn bản và ledger. Giữ cùng checkpoint giúp giảm nhiễu do năng lực mô hình. Số cuộc gọi, prompt, cơ chế phản hồi và ngân sách sinh nội bộ vẫn khác nhau. So với M4–Gemini hoặc Jev chỉ có ý nghĩa ở cấp hệ thống. Báo cáo ETP, chi phí, token và thời gian cùng nhau. Không ngoại suy sang Strict-447.

## Phần giữ nguyên và thích nghi

[Paper, mục 4](https://www.microsoft.com/en-us/research/wp-content/uploads/2024/11/MagenticOne.pdf#page=6) và [mã AutoGen](https://github.com/microsoft/autogen/tree/python-v0.7.5/python/packages/autogen-agentchat/src/autogen_agentchat/teams/_group_chat/_magentic_one) là cơ sở. scripts/bank_controls.py dùng MagenticOneGroupChat của AutoGen 0.7.5 qua Team.run. Giữ nguyên task ledger (facts, plan), progress ledger, phân công theo lượt, kiểm tra vòng lặp, cập nhật và lập lại kế hoạch sau bế tắc, cùng tổng hợp cuối. Bỏ riêng quy tắc cục bộ buộc dừng khi ba chuỗi action giống hệt. Không vô hiệu hóa kết thúc tự nhiên của AutoGen.

- Thay bộ công cụ web, file và code bằng proposer, binder, verifier của API-Bank với cùng schema và lịch sử thực thi. Mỗi lượt worker thực hiện một action, kể cả lượt verifier. Verifier nhận thêm lệnh đã thực thi gần nhất khi có. Không ghép thêm SR, Progress của M4 hay nhánh reviewer riêng.
- Dừng khi Finish trả lời, khi AutoGen kết thúc hoặc hết 10 action môi trường. max_turns=9 theo cách kiểm tra của 0.7.5, có kiểm thử đạt đủ 10. Kết luận văn bản của orchestrator không tạo hiệu ứng API. Lưu riêng ledger_final để kiểm tra khi chấm.
- Nhiệt độ 0, tắt reasoning, 2.048 token mỗi lần gọi orchestrator, 512 mỗi lượt worker. Giữ giới hạn giá và retry của transport v2. Độ trễ và chi phí theo ledger, lưu riêng phản hồi gốc. Đây là bản thích nghi theo benchmark.

Khi replan, một vòng điều phối có thể không gọi worker. Trong kiểm thử giả lập 3 lần bế tắc, hệ thống thực thi 9 action. Khi cho lặp cùng một lệnh mà progress ledger vẫn báo tiến triển, hệ thống thực thi đủ 10. Chuyển thao tác môi trường sang một luồng riêng và đợi kết quả tuần tự để lời gọi dịch thuật có thể chạy vòng lặp bất đồng bộ của nó.

## Ước tính trước chạy

Chạy scripts/estimate_bank_controls.py offline. Phát lại lệnh worker từ 80 trace phát triển đã kiểm hash, dùng chính AutoGen với phản hồi ledger giả, không lấy kết quả ETP để điều chỉnh. Trung bình 2 lần khởi tạo kế hoạch, 3,91 progress ledger và 3,91 worker mỗi task. Xấp xỉ số token bằng byte UTF-8 / 3,5. Trung bình DeepSeek có 21.387 token vào và 1.011 ra, Qwen có 4.734 vào và 97 ra. Dùng giá tham chiếu trong dự án (USD/triệu token), không phải báo giá trực tiếp.

| Kịch bản | DeepSeek vào/ra | Qwen vào/ra | Hệ số lượng token | USD/242 |
|---|---|---|---:|---:|
| Thấp | 0,02 / 0,10 | 0,0425 / 0,0625 | 0,8 | 0,143 |
| Trung tâm | 0,04 / 0,08 | 0,0425 / 0,0625 | 1 | 0,277 |
| Tải cao | 0,06 / 0,40 | 0,05 / 0,07 | 2 | 0,935 |

Ba kịch bản là phân tích độ nhạy. Lần chạy thật có thể dài hơn, nhất là khi replan nhiều hoặc lịch sử dài. Mức 1 USD là đề xuất giới hạn chi riêng nếu chạy Magentic-One trước, không bảo đảm đủ và chưa được cấp phép. Phần dịch vụ từ điển và dịch thuật của 8 task dùng như ETP gốc.

## Vận hành

Từ routerlab, thiết lập môi trường như [kế hoạch SkillOrchestra](APIBANK_SKILLORCHESTRA_PLAN_VI.md). Chạy offline `python -B scripts/run_bank_controls.py --stage magentic`. Inference đòi hỏi cả `--run` và `--max-usd` với mức tích lũy đã duyệt. Lưu riêng tại runs/apibank/controls_ds_v1/test/Magentic-One. Không ghi vào khóa v2 hoặc bảng kết quả cũ. Chỉ dùng trace có locked.json hợp lệ. Dừng để kiểm tra thư mục dở dang trước mọi lần chạy lại. Chấm ETP hậu kiểm trên trace bằng quy trình chung của luận văn.
