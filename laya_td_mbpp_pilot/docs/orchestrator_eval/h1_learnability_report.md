# H1 – Có học được cách chọn worker từ đề bài không?

> **Phân tích khám phá trên toàn bộ 377 bài (dev + test), tách khỏi các kết luận xác nhận** của [báo cáo chính](orchestrator_eval_report.md). Ý tưởng được đề xuất sau khi đã thấy kết quả test của A1–A8. Kết quả không dùng để chọn lại pool hay router.
> Protocol và code được commit (`4cc3cfb`) trước lần chạy đầu tiên trên nhãn thật · ngày 2026-12-13.
> Dấu phẩy là dấu thập phân. CI là khoảng tin cậy 95%, bootstrap theo nhóm đề gần trùng, 10.000 lần.

## 1. Kết luận

1. **Không phát hiện tín hiệu định tuyến với đặc trưng và cỡ mẫu này.** Dù được học từ nhãn thật, probe chính đạt 0,695, còn luôn chọn worker tốt nhất (W_D) đạt 0,698. Chênh lệch Δ = −0,003 [−0,022; 0,017], p hoán vị = 0,758.
2. **Nếu probe này có lợi ích thì lợi ích đó nhỏ.** Cận trên của CI là 0,017, khoảng 14% của khoảng oracle (0,125).
3. **Phép thử đủ nhạy với tín hiệu lớn, không đủ nhạy với tín hiệu nhỏ.** Với nhãn giả có mức tăng tối đa 0,09, CI của Δ nằm trên 0 ở 97% số lần; với 0,06 là 56%, với 0,03 chỉ 12%.
4. **Đề bài có cho biết phần nào khả năng giải được, nhưng chưa rõ có cho biết *worker nào* giải được hay không** (mục 4).

**Không thể kết luận "khoảng oracle là nhiễu".** Kết quả này không phân biệt được ba khả năng: không có tín hiệu, đặc trưng yếu, hoặc thiếu dữ liệu.

## 2. Câu hỏi và cách làm

Báo cáo chính (mục 11) nêu một hạn chế: khi router zero-shot không vượt W_D, không biết do router kém hay do đầu vào không đủ để quyết định. H1 kiểm tra vế thứ hai bằng một bộ phân loại nhỏ **được học từ nhãn đúng/sai thật**, điều mà router A1–A8 không có.

| Thành phần | Thiết lập |
|---|---|
| Nhãn | Plus pass của W_A, W_D, W_E, W_F từ `matrix.csv`; không chạy lại worker |
| Đặc trưng | Chỉ từ đề bài: embedding `bge-small-en-v1.5` (384 chiều) và 27 đặc trưng đơn giản (độ dài, assert, kiểu dữ liệu, độ lồng) |
| Probe chính | Bốn logistic regression L2, mỗi worker một model; chọn worker có xác suất cao nhất |
| Probe phụ | kNN trên embedding; logistic trên TF-IDF; logistic chỉ trên đặc trưng đơn giản |
| Đánh giá | CV lồng nhau 5×5, lặp 10 lần; siêu tham số chỉ chọn ở vòng trong |
| Chống rò rỉ | Các đề gần trùng được gom thành 341 nhóm; mỗi nhóm nằm trọn trong một fold |
| Mốc so sánh | Single-best chọn trên phần train của từng fold; lần nào cũng là W_D |

Lưới siêu tham số có mức điều chuẩn mạnh đến mức probe trở thành "luôn chọn single-best". Nhờ vậy, probe có thể quay về mốc khi không học được gì.

## 3. Kết quả

| Cấu hình | pass@1 | Δ so với single-best [CI 95%] |
|---|---|---|
| **Logistic, embedding + đặc trưng đơn giản (chính)** | **0,695** | **−0,003 [−0,022; 0,017]** |
| kNN, embedding | 0,690 | −0,008 [−0,017; 0,002] |
| Logistic, TF-IDF | 0,693 | −0,005 [−0,018; 0,008] |
| Logistic, đặc trưng đơn giản | 0,694 | −0,004 [−0,008; −0,000] |
| *Single-best (W_D)* | *0,698* | – |
| *Random* | *0,647* | |
| *Oracle* | *0,822* | *+0,125* |

![Δ thật so với hoán vị, khả năng phát hiện và đường cong học](figures/h1_learnability.png)

- **Hoán vị (hình a).** Xáo nhãn giữa các bài rồi chạy lại toàn bộ quy trình 1.000 lần: 75,8% cho Δ bằng hoặc cao hơn Δ thật (p một phía = 0,758).
- **Áp dụng luật đã chốt.** CI của Δ chứa 0 và p không dưới 0,05, nên kết luận thuộc hàng thứ ba của protocol: không phát hiện tín hiệu.
- **Probe không chỉ chép lại W_D.** Nó chọn W_D ở 74% số bài, W_E 16%, W_F 7%, W_A 2%. Phần được và phần mất khi rời W_D gần như bù nhau.

### Thêm dữ liệu chưa giúp thấy rõ (hình c)

| Số bài train | Δ [CI 95%] | Log-loss |
|---|---|---|
| 75 | −0,004 [−0,012; 0,004] | 0,663 |
| 150 | 0,001 [−0,010; 0,011] | 0,650 |
| 225 | 0,000 [−0,014; 0,015] | 0,647 |
| 300 | −0,003 [−0,022; 0,017] | 0,645 |

Log-loss giảm dần, tức xác suất dự đoán tốt lên, nhưng Δ không tăng theo. Với tối đa 300 bài train, không suy ra được điều gì về tập lớn hơn nhiều.

### Nếu chỉ học từ dev

Khi chỉ train trên 100 bài dev và chấm trên 277 bài test, probe chính chọn W_E cho mọi bài và đạt 0,643, thấp hơn W_D 0,076 [0,015; 0,136]. W_E là worker tốt nhất trên dev nhưng không phải trên test, nên 100 bài chưa đủ để xác định ổn định worker tốt nhất. Đây là phép phụ: có 10 nhóm đề gần trùng nằm ở cả dev lẫn test.

## 4. Có dấu hiệu nào khác không?

Protocol cho phép báo cáo thêm hai đại lượng, không dùng để kết luận:

| Đại lượng | Giá trị thật | Trung bình khi hoán vị | p một phía |
|---|---|---|---|
| AUC trung bình khi dự đoán từng worker đúng/sai | 0,551 | 0,454 | 0,001 |
| Lift: pass@1 trừ kỳ vọng khi phân ngẫu nhiên cùng tỉ lệ | 0,012 [−0,003; 0,027] | −0,001 | 0,002 |

**AUC cho thấy đề bài có liên hệ với kết quả đúng/sai**, dù yếu. Điều này chưa phải tín hiệu định tuyến: biết một bài khó với mọi worker không giúp chọn worker.

**p = 0,002 của lift dễ gây hiểu nhầm.** Phép hoán vị xóa cả liên hệ giữa đề bài và *độ khó chung*. Khi không còn gì để học, probe thường bám sát single-best (trung vị của Δ khi hoán vị là −0,001), nên phân phối hoán vị của lift hẹp và p dễ nhỏ. Vì vậy mình làm thêm một phép kiểm tra, **không có trong protocol**: chỉ xáo nhãn giữa các bài có cùng số worker giải được, để giữ nguyên độ khó và chỉ xóa thông tin "worker nào". Kết quả là **p ≈ 0,089**, và CI của lift cũng chứa 0. Phép này giữ nguyên lựa chọn của probe thay vì học lại, nên p chỉ là gần đúng.

**Kể cả nếu lift 0,012 là thật thì vẫn chưa đủ.** Với tỉ lệ chọn hiện tại, rời W_D sang worker yếu hơn làm mất trung bình 0,015, lớn hơn phần thu được.

## 5. Độ nhạy của phép thử (hình b)

Mỗi mức dùng 100 bộ nhãn giả có tín hiệu định tuyến biết trước, giữ tỉ lệ đúng của từng worker như thật.

| Mức tăng tối đa cài vào | Δ trung bình probe đạt được | CI của Δ nằm trên 0 | Δ vượt phân vị 95% của hoán vị |
|---|---|---|---|
| 0 | −0,002 | 0% | 7% |
| 0,03 | 0,004 | 12% | 54% |
| 0,06 | 0,025 | 56% | 94% |
| 0,09 | 0,057 | 97% | 100% |
| 0,12 | 0,090 | 100% | 100% |

- Ở mức 0,06, chỉ 2/100 bộ nhãn giả cho Δ thấp bằng hoặc thấp hơn Δ thật; ở mức 0,03 là 16/100. Do đó, **tín hiệu từ 0,06 trở lên thuộc dạng đã cài khó phù hợp với dữ liệu, còn tín hiệu khoảng 0,03 thì chưa loại trừ được.**
- **Độ nhạy này là lạc quan.** Tín hiệu cài vào là tuyến tính và nằm ngay trong embedding, đúng dạng probe dễ học nhất. Tín hiệu dạng khác có thể lớn hơn mà vẫn bị bỏ sót.

## 6. Ý nghĩa với kết quả của A1–A8

- **Việc router không vượt W_D không nhất thiết do router kém.** Một bộ phân loại được học từ nhãn thật, với đặc trưng đơn giản, cũng không vượt được.
- **Probe có pass@1 cao hơn A2, A3, A4 và A7** 0,040–0,058 trên 377 bài, với CI nằm trên 0. Tuy nhiên, probe học được từ nhãn rằng W_D mạnh nhất, còn router không có thông tin này. Đây không phải so sánh ngang hàng, và không cho thấy probe định tuyến theo bài tốt hơn.
- **Chưa trả lời được** liệu đầu vào giàu hơn (ví dụ lời giải mẫu hay kết quả chạy thử của worker) có giúp khai thác khoảng oracle không.

## 7. Hạn chế

- **Ít dữ liệu:** chỉ 141/377 bài phân biệt được các worker.
- **Đặc trưng nhỏ:** chỉ một model embedding cỡ nhỏ và vài đặc trưng bề mặt. Đặc trưng mạnh hơn có thể cho kết quả khác.
- **Nhãn từ một lần chạy worker:** phần ngẫu nhiên của từng worker, nếu có, nằm trong khoảng oracle và không thể học được.
- **CI có điều kiện trên các model đã fit**, chưa gồm biến động do lấy tập train khác.
- **Đã thấy kết quả test trước khi thiết kế**, nên đây là phân tích khám phá dù protocol được chốt trước khi chạy.

## 8. Tệp và cách tái lập

Từ `experiments/learnability_probe/`, dùng `.venv` của pilot:

```powershell
python run_h1.py selftest
python run_h1.py main curve devtest
python run_h1.py perm control --jobs 12
python analyze_h1.py
```

Toàn bộ chạy trên CPU, không gọi API. Lệnh thứ ba mất khoảng 2 giờ (73 phút hoán vị, 45 phút đối chứng dương) và chạy tiếp được nếu bị ngắt.

- Protocol: `PROTOCOL.md`; kết quả: `results/`.
- `analyze_h1.py` được viết sau khi có kết quả; nó tính p, tỉ lệ phát hiện, phép kiểm tra thêm ở mục 4 và vẽ hình.
