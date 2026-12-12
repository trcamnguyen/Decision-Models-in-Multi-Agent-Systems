# H1 – Trần khả năng học của việc định tuyến: protocol

Chốt và commit **trước** lần chạy đầu tiên trên nhãn thật (2026-12-13). Người dùng đã duyệt kế hoạch, gồm 1.000 lần hoán vị.

**Trạng thái:** phân tích **khám phá** trên toàn bộ 377 bài (dev + test), đề xuất sau khi đã thấy kết quả test của A1–A8. Không dùng để chọn lại pool hay router, và không thuộc họ kiểm định xác nhận.

## Câu hỏi
Từ đề bài, có thể học có giám sát để chọn worker tốt hơn single-best không?

## Dữ liệu
- Nhãn: `matrix.csv`, Plus pass của W_A, W_D, W_E, W_F (ε = 0). Không chạy lại worker.
- Đặc trưng chỉ lấy từ đề bài mà router đã thấy: embedding `BAAI/bge-small-en-v1.5@5c38ec7c` (384 chiều) và 27 đặc trưng đơn giản (độ dài, assert, kiểu dữ liệu, độ lồng).
- Nhóm: các đề có độ giống difflib > 0,8 (thành phần liên thông) tạo 341 nhóm. Mỗi nhóm luôn nằm trọn trong một fold.

## Probe
- **Chính:** `logistic`, 4 logistic regression L2 (embedding + đặc trưng đơn giản), chọn worker có xác suất cao nhất.
- **Phụ:** `knn` (cosine trên embedding), `tfidf`, `simple`. Không dùng để thay kết luận của probe chính.
- Lưới `C` = 1e-6…1, `k` = 5…160 và toàn bộ. Đầu lưới có điều chuẩn mạnh nhất cho ra đúng single-best, nên probe luôn có thể quay về mốc.
- CV lồng nhau 5×5 theo nhóm, 10 lần lặp, seed 2026. Vòng trong chọn một siêu tham số chung theo log-loss trung bình của 4 worker. Chuẩn hóa và TF-IDF chỉ fit trên phần train.

## Phép đo
1. **Δ (chính):** pass@1 của probe − pass@1 của single-best chọn trên fold train, trung bình 10 lần lặp. CI 95% bootstrap theo nhóm, 10.000 lần. CI này có điều kiện trên các model đã fit.
2. **Hoán vị:** xáo nguyên hàng nhãn giữa các bài, chạy lại toàn bộ CV lồng nhau, 1.000 lần. p một phía = (1 + số lần Δ hoán vị ≥ Δ thật) / 1.001. p của "lift" và AUC chỉ báo cáo thêm.
3. **Lift:** pass@1 − kỳ vọng khi phân worker ngẫu nhiên cùng tỉ lệ (như mục 4.2 của báo cáo chính). Trong CV, lift lệch âm nhẹ khi không có tín hiệu, nên phải đọc cùng phân phối hoán vị.
4. **Đối chứng dương:** nhãn giả có tín hiệu tuyến tính theo một hướng ngẫu nhiên trong 20 PC đầu, mức tăng tối đa 0 / 0,03 / 0,06 / 0,09 / 0,12, 100 bộ mỗi mức. Đây là tình huống **thuận lợi** cho probe, nên độ nhạy đo được là lạc quan.
5. **Đường cong học:** 75, 150, 225, 300 bài train, cùng fold test.
6. **Phụ:** train trên dev 100 bài, chấm trên test 277 bài.

## Luật kết luận (theo probe chính)
| Kết quả | Kết luận được phép |
|---|---|
| CI của Δ nằm trên 0 | Một phần khoảng oracle học được khi có nhãn |
| p hoán vị < 0,05 nhưng CI của Δ chứa 0 | Có tín hiệu yếu, chưa đủ để vượt single-best ở cỡ mẫu này |
| Cả hai đều không | Không phát hiện tín hiệu với đặc trưng và cỡ mẫu này; báo cận trên CI của Δ và độ nhạy từ đối chứng dương |

Không trường hợp nào được kết luận "khoảng oracle là nhiễu": kết quả null không phân biệt được "không có tín hiệu" với "đặc trưng yếu" hay "thiếu dữ liệu". Probe có nhãn còn router là zero-shot, nên probe thắng cũng không có nghĩa router zero-shot có thể đạt mức đó.

## Kiểm tra trước khi chạy (chỉ nhãn giả)
`run_h1.py selftest`: fold không cắt nhóm; nhãn held-out không ảnh hưởng dự đoán; đầu lưới trùng single-best. Với 12 bộ nhãn giả mỗi mức, CI > 0 ở 0/12, 2/12, 4/12, 12/12, 12/12 tương ứng mức tăng 0; 0,03; 0,06; 0,09; 0,12.
