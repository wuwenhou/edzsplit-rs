# Báo cáo kỹ thuật: tạo EPLAN EDZ từ thư viện EUCHNER MGB PROFINET

Ngày 03/12/2026. Trạng thái: STRUCTURAL PASS; EPLAN IMPORT NOT TESTED. Đây là nghiên cứu tái tạo EDZ từ dữ liệu chính hãng, không phải EDZ phát hành bởi Data Portal.

## 1. Nguồn và kết quả tái lập
Nguồn: https://assets2.euchner.de/uploads/MGB_PN.zip (bản người dùng tải: 52.891.431 bytes; SHA-256 0f7136cd544509d129f3817fb2a664960333ac2c74175e50a3b244bba4e9db5a). Golden EDZ do người dùng cung cấp: SIE.3TH3022-0BC4.edz, 15.690.155 bytes, SHA-256 c18ea06bfdb4266881656239c9d0643ff09a3994a17624a64fcb3b465cbcbb55. Mã tham chiếu tại commit bcd5fca25a2bc480120feef7e78240079ca6fdd8: src/model.rs, src/archive/writer.rs, src/payload.rs, src/verify.rs, src/split.rs, src/selftest.rs. Báo cáo schema upstream: https://github.com/wuwenhou/edzsplit/blob/master/docs/REPORT.vi.md.

195 ZIP con, 195 XML, 195 EMA, 195 PDF, 178 JPG, 3 GIF, 14 part không ảnh; 23.709 functiontemplate. 195 part number không trùng. Đã tạo và chạy lại toàn bộ 195 EDZ độc lập + EDZ tổng. Libarchive đọc lại tất cả member, so byte với nguồn đã chuẩn bị, parse XML, resolve locator và MD tokens. Replay bảng CSV byte-identical và EDZ tổng byte-identical. Không thử EPLAN thật.

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| 105283.edz | 917201 | 43f2911216e775b6047480d020c18b8a23ce59458b762ca3ae81c295b8070349 |
| EUCHNER_MGB_PN_195.edz | 126828947 | 6274fc936dffd7548f6942688bea14456e0f49c2c97fe3558cf3d7fbed5c4230 |
| EUCHNER_MGB_PN_195_single_EDZ.zip (lần đầu, timestamp ZIP có thể thay đổi) | 52829920 | dd0cefb5435a6840af68f2f859ff3b9aa9b7c7561936d1a9ee23a2435098e545 |

## 2. Container
EDZ mẫu dùng magic 37 7A BC AF 27 1C (7z), không phải đổi đuôi ZIP. Writer Copy upstream: header 32 byte, version 00 04; CRC32 start header, next header offset từ byte 32, size, CRC32; một folder, một packed stream, coder Copy 00, substream sizes trừ member cuối, CRC32 của dữ liệu concatenated, tên UTF-16LE kết thúc NUL. Variable-length integer theo writer.rs. Tên member dùng '/', locator dùng backslash. Manifest ở cuối archive, không có thư mục bọc. Một member có thể được nhiều item tham chiếu.

Manifest 2.0: manifest/packages/package(type, key, name)/items/item(type,name,locator). Đường dẫn: items/{type}/{locator đổi backslash sang slash}. Part XML giữ nguyên root EPLAN.PartsManagement, count=1, build=131, length-unit mm của EUCHNER; không ép build 137.1 của Siemens. Golden Siemens có gmacro/ecabinetmacro, supplier, 5 document item (1 và 2 dùng chung PDF), 10 member vật lý kể cả manifest. Không tự thêm các loại này cho hãng khác.

| XML property | manifest type/name | thư mục |
|---|---|---|
| Part record | partxml/part | items/partxml/KEY.part.xml |
| Manufacturer | partxml/manufacturer | items/partxml/Euchner.manufacturer.xml |
| P_ARTICLE_GROUPSYMBOLMACRO | macro/groupsymbolmacro | $(MD_MACROS) → items/macro |
| P_ARTICLE_MACRO | macro/graphicmacro | $(MD_MACROS) → items/macro |
| P_ARTICLE_PICTUREFILE | picture/picturefile | $(MD_IMG) → items/picture |
| P_ARTICLE_EXTERNAL_DOCUMENT_n | document/externalDocumentn | $(MD_DOCUMENTS) → items/document |

groupsymbolmacro suy ra từ property EUCHNER và báo cáo upstream, không có trong golden Siemens. Kiểm chứng EPLAN bắt buộc.

## 3. Các phát hiện quan trọng
- Lấy khóa từ P_ARTICLE_PARTNR, không từ tên ZIP, giữ nguyên manufacturer "Euchner". Không tự đặt prefix EUC/EUC_N. 122337_B và 122337_C là hai part thực sự, cùng order number 122 337 MGB-L2HEB-PNC-L và type MGB-L2HEB-PNC-L. Không có key 122337 trần. Không gộp theo order number.
- 8 nhóm tên macro có nội dung khác: mgb_pn_r_116265.ema, mgb_pn_l_116265.ema, mgb_pna_r_114431.ema, mgb_pna_l_121928.ema, mgb_pna_r_121918.ema, mgb_pna_r_121909.ema (3 hash), mgb_pna_r_124826.ema, mgb_pna_l_124826.ema (còn lại 2 hash). Index theo lowercase + SHA256, nếu xung đột chuyển macro vào EUC\MGB\{partkey}\{file}; sửa cả payload và locator. Deduplicate chỉ khi path và bytes bằng nhau.
- Giữ nguyên EMA, PDF, ảnh, variant và functiontemplate. 14 part không ảnh là hợp lệ; không tạo ảnh giả. Không có CAD 3D riêng. Không sửa metadata kỹ thuật. Bỏ root database vì path máy nguồn.
- Tạo manufacturer XML tối thiểu root build 131, address class=12, P_PART_ADDRESS_SHORTNAME/ LONGNAME=Euchner, P_PART_ADDRESS_NAME1=EUCHNER. Đây là giả định cần oracle, không phải metadata xác nhận từ hãng. Không thêm supplier tùy ý.
- PDF bổ sung vào slot P_ARTICLE_EXTERNAL_DOCUMENT_1..10 trống đầu tiên, giữ URL cũ; token $(MD_DOCUMENTS)\EUC\MGB\{file}, newline, en_US@Product document;. Gán manifest externalDocumentn tương ứng. Ảnh chuẩn hóa case theo tên file thật.

## 4. Pipeline
Đọc ZIP ngoài và ZIP con, CRC check; parse XML, lập index conflict; chuẩn bị asset và XML; serialize manifest; writer Copy; đọc lại bằng libarchive, assert bytes, parse XML, check manifest key/version/count, kiểm tra cả locator và MD path, không dư member; ghi SHA CSV, EDZ tổng, ZIP 195. Chạy lại độc lập vào output mới. Xem scripts/build_euc.py và scripts/read7.py. Prototype chỉ cho corpus EUCHNER cụ thể; không dùng Python -O (assert), không dùng với input hostile hoặc production trước khi hardening.

## 5. Tái lập
Ubuntu/Debian: cài python3-lxml và libarchive runtime; hoặc pip install lxml. Tải ZIP từ URL hãng, kiểm SHA-256. Chạy:
    python3 research/euchner-edz/scripts/build_euc.py MGB_PN.zip --out replay
    sha256sum replay/EUCHNER_MGB_PN_195.edz
    edzsplit verify replay/105283.edz --strict
    7z t replay/EUCHNER_MGB_PN_195.edz
Kiểm SHA tổng và CSV. ZIP ngoài có timestamp khác giữa lần chạy. Thư mục replay/euc_edz_work phải chưa tồn tại. Tool Rust verify không thay thế oracle EPLAN.

## 6. Kiểm thử còn thiếu / acceptance
Tạo scratch database trên Windows có EPLAN, ghi version/build/license và backup. Import lần lượt 105283 (macro conflict), 122337_B/C (revision), 127371 (không ảnh), rồi file tổng. Kiểm part ID, order/type, variants, template count, manufacturer, chèn macro vào sơ đồ thực, hình ảnh, mở PDF, không ghi đè nhầm các macro khác byte, reimport, export lại EDZ. Lưu screenshot/log, so normalized XML và asset SHA. Chưa thực hiện bất kỳ bước nào trong EPLAN. Nếu lỗi, kiểm build 131, groupsymbolmacro, manufacturer, slot document và path; không bỏ template để che lỗi. Chỉ gắn IMPORT_VERIFIED khi tất cả tiêu chí đạt.

## 7. Bước phát triển tiếp theo
Lệnh Rust create riêng (không đổi split), adapter theo hãng, model normalized, manifest/closure, conflict policy, deterministic writer, atomic output, dry-run, JSONL report, strict verify, independent reader. Bổ sung giới hạn ZIP bomb/memory, path traversal, duplicate entries, case-insensitive Windows collisions, XML DTD/entities, Unicode, missing asset, zero-byte và rollback. Dùng test synthetic trong repo, và tái lập vendor corpus từ link hãng khi có quyền. License MIT của upstream chỉ áp dụng code, không tự áp dụng cho macro/PDF/ảnh. File vendor mẫu thực nằm trong gói bàn giao tải riêng của người dùng; repo public chỉ giữ manifest mô tả, code, hướng dẫn tái lập và fixture tổng hợp.