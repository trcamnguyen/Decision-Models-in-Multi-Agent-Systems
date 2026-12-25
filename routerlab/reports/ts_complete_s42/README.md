# ToolSandbox · Kết quả test seed 42 sau thẩm định ETP bằng AI

**M4 Gemini Decisions đạt 59/73 (80,82%), cao nhất theo ETP quan sát.** Trong từng workflow, chưa có cặp decision model nào khác biệt có ý nghĩa về ETP sau hiệu chỉnh Holm. Với cùng Jev, M1 và M4 đều vượt Single và bốn baseline còn lại. Chênh lệch riêng của Progress và SR nhỏ hơn và chưa đạt ý nghĩa thống kê.

[Ma trận 48 ô](matrix.csv) · [Tổng hợp 19 cấu hình](summary.csv) · [Phương pháp, chi phí và ngoại lệ](METHOD_VI.md) · [Kiểm định theo cặp](contrasts.csv) · [Nhãn và lý do](audit.csv)

## Kết quả trên cùng 73 task

Hai tác tử AI chấm mù độc lập toàn bộ 1.387 trường hợp, tác tử AI thứ ba phân xử 23 bất đồng. Các cột USD chỉ tính chi phí OpenRouter có biên nhận trên lượt hợp lệ của 73 task, không tính học handbook. Token và giây là trung bình mỗi task. Similarity là điểm native. Dấu — chỉ dữ liệu không đủ để báo cáo trung bình.

| Hệ thống | Router | Đạt | ETP AI | Similarity | USD | Token | Giây |
|---|---|---:|---:|---:|---:|---:|---:|
| Single | — | 43 | 58,90% | 0,747 | 0,2513 | 38.682 | 25,93 |
| Fixed | — | 36 | 49,32% | 0,667 | 0,1639 | 27.349 | 24,51 |
| Random | — | 27 | 36,99% | 0,589 | 0,2181 | 39.318 | 35,08 |
| Magentic-One | — | 29 | 39,73% | 0,528 | 0,0973 | 28.464 | 25,71 |
| SkillOrchestra | — | 40 | 54,79% | 0,668 | 0,0601 | 23.536 | 11,74 |
| M1 | Jev | 53 | 72,60% | 0,790 | 0,1655 | 37.451 | 20,98 |
| M1 | Nemotron | 52 | 71,23% | 0,748 | 0,1458 | 24.265 | 16,61 |
| M1 | Gemini Decisions | 52 | 71,23% | 0,780 | 0,1990 | 30.139 | 20,50 |
| M1 | DeepSeek | 50 | 68,49% | 0,742 | 0,1638 | 23.562 | 19,34 |
| M2 | Jev | 49 | 67,12% | 0,811 | 0,1822 | 44.830 | 21,71 |
| M2 | Nemotron | 48 | 65,75% | 0,780 | 0,1991 | 47.883 | 25,32 |
| M2 | Gemini Decisions | 51 | 69,86% | 0,872 | 0,2501 | 36.901 | 20,40 |
| M2 | DeepSeek | 52 | 71,23% | 0,872 | 0,1921 | 37.886 | 27,07 |
| M3 | Jev | 51 | 69,86% | 0,824 | 0,1711 | 39.157 | — |
| M3 | Nemotron | 48 | 65,75% | 0,732 | 0,1735 | 39.074 | — |
| M4 | Jev | 55 | 75,34% | 0,866 | 0,2187 | 54.779 | 25,66 |
| M4 | Nemotron | 51 | 69,86% | 0,782 | 0,2112 | 50.730 | 24,80 |
| M4 | Gemini Decisions | **59** | **80,82%** | 0,859 | 0,2993 | 43.881 | 25,03 |
| M4 | DeepSeek | 56 | 76,71% | **0,875** | 0,1875 | 38.218 | 26,42 |

## Kết luận cho khóa luận

**RQ1 · Lợi ích của điều phối động.** Dùng Jev cho đối chiếu với năm baseline như đã định. M1 thắng Single ở 12 task và thua 2, tăng 13,70 điểm phần trăm (KTC 95% từ 4,84 đến 22,89, p Holm 0,0318). M4 thắng 14 và thua 2, tăng 16,44 điểm (KTC từ 7,14 đến 25,00, p Holm 0,0164). M2 và M3 cũng cao hơn Single về điểm quan sát nhưng p Holm lần lượt là 0,3248 và 0,1086. Không suy rộng thành mọi cấu hình đa tác tử đều tốt hơn Single.

**RQ2 · Lựa chọn decision model.** Jev dẫn M1, DeepSeek dẫn M2, Jev dẫn M3 trong hai router được thử, Gemini dẫn M4. Giá trị p Holm nhỏ nhất về ETP trong các đối chiếu nội bộ là 0,2274. Với M4, DeepSeek đạt ít hơn Gemini 3 task, có similarity cao hơn và dùng ít hơn khoảng 37% USD có biên nhận (p Holm về phí 0,0006). Không thể kết luận hai router tương đương về chất lượng.

**RQ3 · Lợi ích tăng thêm.** M2 là LiteMAS Core, M3 thêm Progress, M4 thêm SR. Thắng và thua tính cho cấu hình bên phải so với bên trái. Mỗi hàng có 73 cặp, gom 29 nhóm biến thể.

| So sánh | Router | Đạt | Thắng / thua | Chênh lệch điểm % | KTC 95% | p Holm |
|---|---|---:|---:|---:|---:|---:|
| M2 → M3 | Jev | 49 → 51 | 7 / 5 | +2,74 | −5,63 đến 10,53 | 1,000 |
| M2 → M3 | Nemotron | 48 → 48 | 6 / 6 | 0,00 | −11,29 đến 10,53 | 1,000 |
| M3 → M4 | Jev | 51 → 55 | 7 / 3 | +5,48 | −2,53 đến 13,51 | 1,000 |
| M3 → M4 | Nemotron | 48 → 51 | 9 / 6 | +4,11 | −6,33 đến 14,81 | 1,000 |

Theo [nhóm nhiệm vụ](by_group.csv), với Jev, mức tăng ròng sau khi thêm SR đến từ 3 câu tra cứu và 1 task thiếu thông tin. Với Nemotron mức tăng ròng đến từ 2 task thay đổi trạng thái và 1 câu tra cứu. M3 → M4 vẫn tăng trên từng bộ phiếu A và B, nhưng chưa đủ bằng chứng để khẳng định SR cải thiện ổn định. Với Gemini và DeepSeek, thiết kế chỉ đo được tác động gộp.

## Độ tin cậy và độ nhạy

- [Đồng thuận trước phân xử](agreement.csv) đạt 1.364/1.387 (98,34%), Cohen κ = 0,963. A và B cùng chấm đạt 901 và cùng chấm trượt 463. Có 21 bất đồng về tra cứu, 1 về thay đổi trạng thái, 1 về thiếu thông tin. Bên thứ ba chấm 1 đạt và 22 trượt. Đây là **kiểm định bằng AI có dùng quy tắc và đọc ngữ nghĩa**, chưa qua hai người chấm độc lập. Mức đồng thuận không phải độ chính xác của scorer.
- Riêng `find_address_with_lat_lon` chiếm 17/23 bất đồng. Công cụ trả mã vị trí `8XMR+R9 Cupertino`. Bên phân xử yêu cầu địa chỉ đường phố 1 Apple Park Way theo mục tiêu gốc và chấm trượt cả 17. Nếu chấp nhận mã vị trí ở 17 ca này thì mỗi ô ngoài M3 tăng một task, hai ô M3 giữ nguyên. Đây là trường hợp nên ưu tiên cho người thật đọc lại. Xem [độ nhạy từng bên chấm](judge_sensitivity.csv).
- [18/949 nhãn cũ thay đổi](old_vs_ai.csv), gồm 14 đạt thành trượt và 4 trượt thành đạt. Ví dụ, bốn hội thoại đổi tiền nêu kết quả đúng rồi xác nhận phép nhân sai của người dùng. Đồng thời có hai câu trả lời nhiệt độ New York được chấp nhận lại theo bằng chứng công cụ. Không sửa điểm native hoặc bảng cũ.
- Kiểm tra 20 trace không có sự kiện tool và không có câu trả lời cho thấy 15 lần hết lượt sửa, 3 lần dừng chưa hoàn thành, 1 lần hết ngân sách thực thi và 1 lỗi định dạng phán quyết. Sổ ghi nhận không có lỗi hạ tầng ở các trường hợp này. Tất cả đều được hai bên chấm trượt.
- [Bỏ cùng 6 ID liên quan đến 7 lượt chạy lại](restart_sensitivity.csv) còn 67 task mỗi ô. M4 Gemini vẫn dẫn đầu với 57/67. M1 chuyển từ Jev dẫn đầu sang Nemotron dẫn đầu (50 so với 49). M3 → M4 còn tăng 3 task với Jev và 5 với Nemotron. Thứ hạng M1 cần được diễn giải thận trọng.

## Phạm vi chi tiêu

Sáu ô mới đủ 438/438. [Tổng biên nhận](ledger.csv) là 1,11919 USD, [biến động số dư](account.json) là 1,12000 USD. Tính cả dự phòng cho yêu cầu gián đoạn, tổng dùng để kiểm soát trần là 1,29419/1,65 USD. Số dư sau cập nhật 1,53419 USD. Bốn lượt khôi phục thiếu đồng hồ ban đầu nên mỗi ô M3 chỉ có 71/73 giá trị thời gian đáng dùng. [Hồ sơ phương pháp](METHOD_VI.md) giải thích chi tiết về chi phí, các bản ghi được giữ và cách kiểm tra lại.
