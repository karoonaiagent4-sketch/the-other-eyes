# ตรวจทีม Agent และ Baseline (Head Agent, 2026-12-08)

ข้อมูลที่ใช้: `agents/prompts.json`, `agents/show_bible.md`, `worker/*.py`, ผลรีวิวจริง 6 เวอร์ชันใน `state/reviews/` (STORY-001, 002, 004, 005) ตัวเลขทั้งหมดคำนวณได้ซ้ำด้วย `python worker/learn.py baseline --force`

## โครงสร้างทีมจริง (10 agent ไม่เพิ่มตำแหน่งใหม่)
| ตำแหน่งในภารกิจ | Agent ที่มีอยู่จริง |
|---|---|
| Head Agent / Creative Director | head_producer |
| Research Agent | research |
| Content Strategist / Scriptwriter | story_director |
| Graphic Designer / Visual Agent | visual_design |
| Video Editor / Production Agent | editing_sound |
| Quality Assurance / Compliance | post_production_review (ไฟล์ที่เรนเดอร์) + final_qc (นโยบาย ลิขสิทธิ์ ข้อความ) |
| Publishing / Growth Agent | publishing |
| Data Analyst Agent | analytics |
| (มีอยู่แล้ว) | learning: เป็นผู้รันวงจรเรียนรู้นี้ |

## Baseline (วันที่ 2026-12-08)
- ผ่านรีวิวตั้งแต่รอบแรก: 0 จาก 3 เรื่องที่มีผลรีวิวรอบแรก (STORY-002, 004, 005)
- ปัญหาระดับ REVISE เฉลี่ย 7.0 ต่อเวอร์ชัน
- ปัญหาทั้งหมดแยกตาม agent: Visual Design 29, Editing & Sound 22, Story Director 3
- เสียงสำคัญที่ตรวจแล้วไม่ได้ยินเหนือเสียงพื้นหลัง: 100% ของที่ตรวจ (STORY-004, 005)
- Checklist show bible (13 ข้อ ตรวจด้วยโค้ด): เฉลี่ย 79.7/100 ข้อที่ตกบ่อยคือ ความยาว 60-90 วิ (5 จาก 6), จำนวนช็อต 8-14 (5 จาก 6)
- ความยาวจริง: 76, 28, 28, 32, 32, 28 วินาที
- ตัวเอก: robot vacuum 1 เรื่อง, octopus 3 เรื่องติดกัน
- Performance: ยังไม่มีคลิปเผยแพร่ที่มี analytics จึงยังไม่มี baseline ด้านผู้ชม

## จุดแข็งและจุดอ่อนของแต่ละ Agent (จากข้อมูลข้างบน)
| Agent | จุดแข็ง | จุดอ่อนที่เห็นจากข้อมูล | ภารกิจเรียนรู้ลำดับแรก |
|---|---|---|---|
| Head Producer | กฎ quota, การกันงานซ้ำในพรอมต์ | ปล่อยให้ตัวเอกซ้ำ (octopus 3 เรื่อง) และคลิปสั้นกว่าเป้าผ่านไปถึงรีวิว | creative direction, workflow bottleneck |
| Research | แยก fact/fiction และแนบลิงก์ | เสนอไอเดียซ้ำ, แหล่งของ STORY-001 ไม่มี URL | source verification, เรื่องที่ยังไม่ถูกเล่า |
| Story Director | hook ใน 5 วิ, มีคำถามหลักทุกเรื่อง | บทสั้น 28-32 วิ 4-5 ช็อต (เป้า 60-90 วิ 8-14 ช็อต), ไม่ระบุเสียงที่เป็นเบาะแส | โครงเรื่อง 60-90 วิ, hook, emotional peak |
| Visual Design | ภาพผ่าน must_see ทุกเรื่อง | ตัวเอกเล็กเกินบนมือถือ, การเปลี่ยนสีไม่ชัด, ความต่อเนื่องของสี | ขนาดตัวเอกบนจอมือถือ, ความต่อเนื่องของภาพ AI |
| Editing & Sound | loudness -14 LUFS ตรงเป้าทุกไฟล์ | เสียงสำคัญจมใต้เสียงพื้นหลังซ้ำ 2 เรื่อง, ภาพนิ่งค้างเกิน 2.5 วิ, true peak เกิน | การ mix ให้เสียงสำคัญเด่น, การเคลื่อนกล้องบนภาพนิ่ง |
| Post-Production Review | จับปัญหาได้จริงทุกเวอร์ชัน | timecode ของโมเดลภาพมักเป็น 00:00 แม้ปัญหาอยู่ช็อตหลัง, ขอให้เห็น "หน้านักดำน้ำ" ซึ่งขัดกับกฎห้ามใบหน้าคนจริงของ Visual Design | การหา artefact, root cause |
| Final QC | ตรวจกฎแพลตฟอร์มและห้ามลิงก์ในแคปชัน | ยังไม่มีระบบเฝ้าดูนโยบายที่เปลี่ยน | ติดตามหน้านโยบาย YouTube/Meta (page watch) |
| Publishing | idempotency, ตรวจ hash ก่อนโพสต์ | ยังไม่มีข้อมูลการโพสต์จริงให้เรียน | แหล่งทางการเรื่อง Shorts/Reels |
| Analytics | กฎไม่สรุปจากตัวอย่างน้อย | ยังไม่มีข้อมูลจริง | retention, การออกแบบการทดลอง |
| Learning | มีกฎทดลองทีละตัวแปรอยู่แล้ว | ก่อนวันนี้ยังไม่มีโค้ดรันจริง | ประเมินผลลัพธ์ LLM ด้วย rubric |

ข้อสังเกตข้ามทีม (ส่งให้ Head Producer): รีวิวขอให้ "เห็นหน้านักดำน้ำ" 4 ครั้ง แต่ prompt ของ Visual Design ห้ามใบหน้าคนจริง การแก้ตามรีวิวแบบนี้จะวนไม่จบ ควรตัดสินว่าจะเปลี่ยนเรื่องให้ไม่ต้องใช้ใบหน้า หรือปรับกฎรีวิว เป็นเรื่องที่เจ้าของต้องเลือก

## Learning Roadmap รายตัว
หัวข้ออยู่ใน `knowledge/roster.json` (ช่อง `topics`) ระบบเลือกหัวข้อที่เรียนน้อยที่สุดก่อน และไม่ซ้ำหัวข้อภายใน 3 วัน เรียงลำดับให้หัวข้อที่แก้จุดอ่อนข้างบนมาก่อน
