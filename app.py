
import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, date
from io import StringIO

APP_TITLE = "과제 수행 체크 앱 (Assignment Checker)"
DEFAULT_ROSTER_COLS = ["student_id", "name", "class"]
DEFAULT_ASSIGNMENT_COLS = ["assignment_id", "title", "due_date", "max_points"]

def init_state():
    if "roster" not in st.session_state:
        st.session_state.roster = pd.DataFrame(columns=DEFAULT_ROSTER_COLS)
    if "assignments" not in st.session_state:
        st.session_state.assignments = pd.DataFrame(columns=DEFAULT_ASSIGNMENT_COLS)
    if "records" not in st.session_state:
        # records: dict of assignment_id -> dataframe with student rows + status cols
        st.session_state.records = {}
    if "active_assignment" not in st.session_state:
        st.session_state.active_assignment = None

def template_roster():
    df = pd.DataFrame([
        {"student_id": "S001", "name": "김민서", "class": "4-1"},
        {"student_id": "S002", "name": "이도윤", "class": "4-1"},
        {"student_id": "S003", "name": "박서준", "class": "4-2"},
    ])
    return df

def template_assignments():
    df = pd.DataFrame([
        {"assignment_id": "A001", "title": "분수 나눗셈 연습지", "due_date": date.today().isoformat(), "max_points": 10},
        {"assignment_id": "A002", "title": "우리 동네 조사 보고서", "due_date": date.today().isoformat(), "max_points": 20},
    ])
    return df

def ensure_record_table(assignment_id):
    if assignment_id not in st.session_state.records:
        # build base from roster
        base = st.session_state.roster.copy()
        for col in ["completed", "score", "link", "feedback", "submitted_at"]:
            if col == "completed":
                base[col] = False
            elif col == "score":
                base[col] = np.nan
            elif col == "submitted_at":
                base[col] = pd.NaT
            else:
                base[col] = ""
        st.session_state.records[assignment_id] = base

def merge_with_roster(existing_df):
    # Keep only known columns and left-join to current roster to ensure all students exist
    base = st.session_state.roster.copy()
    known_cols = set(["student_id","name","class","completed","score","link","feedback","submitted_at"])
    extra_cols = [c for c in existing_df.columns if c not in known_cols]
    df = base.merge(existing_df[[c for c in existing_df.columns if c in known_cols]],
                    on=["student_id","name","class"], how="left", suffixes=("","_old"))
    # fill defaults
    if "completed" not in df.columns: df["completed"] = False
    if "score" not in df.columns: df["score"] = np.nan
    if "link" not in df.columns: df["link"] = ""
    if "feedback" not in df.columns: df["feedback"] = ""
    if "submitted_at" not in df.columns: df["submitted_at"] = pd.NaT
    # keep any extra columns at end (not editable but preserved on export)
    for col in extra_cols:
        if col not in df.columns:
            df[col] = existing_df[col]
    return df

def sidebar():
    st.sidebar.header("데이터 업로드 / 관리")
    st.sidebar.markdown("**1) 명단 업로드 (CSV)**  \n필수 컬럼: `student_id, name, class`")
    roster_file = st.sidebar.file_uploader("roster.csv 업로드", type=["csv"], key="roster_upload")
    if st.sidebar.button("샘플 roster.csv 내려받기"):
        csv = template_roster().to_csv(index=False).encode("utf-8-sig")
        st.download_button("샘플 roster.csv 다운로드", csv, file_name="roster_sample.csv", mime="text/csv", key="dl_roster", use_container_width=True)
    if roster_file is not None:
        df = pd.read_csv(roster_file)
        missing = [c for c in DEFAULT_ROSTER_COLS if c not in df.columns]
        if missing:
            st.sidebar.error(f"명단 CSV에 다음 컬럼이 필요합니다: {missing}")
        else:
            st.session_state.roster = df.sort_values(["class","name"]).reset_index(drop=True)
            st.sidebar.success(f"명단 {len(df)}명 로드 완료")

    st.sidebar.markdown("---")
    st.sidebar.markdown("**2) 과제 목록 업로드 (CSV)**  \n필수 컬럼: `assignment_id, title, due_date, max_points`")
    asg_file = st.sidebar.file_uploader("assignments.csv 업로드", type=["csv"], key="asg_upload")
    if st.sidebar.button("샘플 assignments.csv 내려받기"):
        csv = template_assignments().to_csv(index=False).encode("utf-8-sig")
        st.download_button("샘플 assignments.csv 다운로드", csv, file_name="assignments_sample.csv", mime="text/csv", key="dl_asg", use_container_width=True)
    if asg_file is not None:
        df = pd.read_csv(asg_file, dtype={"assignment_id":str, "title":str})
        # normalize date
        if "due_date" in df.columns:
            try:
                df["due_date"] = pd.to_datetime(df["due_date"]).dt.date.astype(str)
            except Exception:
                pass
        missing = [c for c in DEFAULT_ASSIGNMENT_COLS if c not in df.columns]
        if missing:
            st.sidebar.error(f"과제 CSV에 다음 컬럼이 필요합니다: {missing}")
        else:
            st.session_state.assignments = df.reset_index(drop=True)
            st.sidebar.success(f"과제 {len(df)}개 로드 완료")

    st.sidebar.markdown("---")
    st.sidebar.markdown("**3) 특정 과제의 제출현황 CSV 로드 (선택)**  \n열: `student_id,name,class,completed,score,link,feedback,submitted_at`")
    rec_file = st.sidebar.file_uploader("submission_status.csv 업로드", type=["csv"], key="rec_upload")
    if rec_file is not None and st.session_state.active_assignment:
        df = pd.read_csv(rec_file)
        df = merge_with_roster(df)
        st.session_state.records[st.session_state.active_assignment] = df
        st.sidebar.success("제출현황 CSV 병합 완료")

def metrics(df, max_points):
    total = len(df)
    completed = int(df["completed"].sum())
    rate = 0 if total == 0 else (completed/total)*100
    avg = df["score"].dropna().mean() if "score" in df.columns else np.nan
    c1, c2, c3 = st.columns(3)
    c1.metric("완료 수 / 전체", f"{completed} / {total}")
    c2.metric("완료율", f"{rate:.1f}%")
    c3.metric("평균 점수", f"{avg:.1f}" if pd.notna(avg) else "-")

def render_assignment_editor():
    st.subheader("과제 현황 편집")
    if st.session_state.assignments.empty:
        st.info("먼저 **과제 목록**을 업로드하세요. (샘플을 내려받아 시작할 수 있어요)")
        return

    # Choose assignment
    titles = st.session_state.assignments["title"].tolist()
    ids = st.session_state.assignments["assignment_id"].tolist()
    idx_map = {f"{t} ({i})": i for t, i in zip(titles, ids)}
    selected_label = st.selectbox("과제를 선택하세요", list(idx_map.keys()))
    asg_id = idx_map[selected_label]
    st.session_state.active_assignment = asg_id

    # Ensure record table
    ensure_record_table(asg_id)

    # Assignment info
    asg = st.session_state.assignments[st.session_state.assignments["assignment_id"]==asg_id].iloc[0]
    due = asg.get("due_date", "")
    max_points = asg.get("max_points", 0)
    st.caption(f"마감일: {due} · 만점: {max_points}")

    # Filter by class
    classes = ["전체"] + sorted(st.session_state.roster["class"].dropna().unique().tolist())
    sel_class = st.selectbox("학급 필터", classes)
    df = st.session_state.records[asg_id]
    view_df = df if sel_class == "전체" else df[df["class"] == sel_class].copy()

    # Editable table
    column_config = {
        "student_id": st.column_config.TextColumn("ID", disabled=True, help="학생 고유 ID"),
        "name": st.column_config.TextColumn("이름", disabled=True),
        "class": st.column_config.TextColumn("학급", disabled=True),
        "completed": st.column_config.CheckboxColumn("완료"),
        "score": st.column_config.NumberColumn("점수", min_value=0, max_value=int(max_points) if pd.notna(max_points) else None, step=1),
        "link": st.column_config.LinkColumn("제출 링크/URL", help="구글 설문/드라이브, 패들렛 등"),
        "feedback": st.column_config.TextColumn("피드백"),
        "submitted_at": st.column_config.DatetimeColumn("제출 시각"),
    }

    edited = st.data_editor(
        view_df,
        column_config=column_config,
        hide_index=True,
        use_container_width=True,
        num_rows="fixed"
    )

    # Write back to main records
    if sel_class == "전체":
        st.session_state.records[asg_id] = edited
    else:
        # merge edited rows back
        base = st.session_state.records[asg_id]
        base.update(edited.set_index(["student_id","name","class"]))
        st.session_state.records[asg_id] = base.reset_index()

    # Metrics
    metrics(st.session_state.records[asg_id], max_points)

    # Quick actions
    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("모두 완료로 표시 (현재 보기)", use_container_width=True):
            st.session_state.records[asg_id].loc[st.session_state.records[asg_id]["class"].isin(
                edited["class"].unique()
            ), "completed"] = True
            st.success("선택된 학급(들) 모두 완료 처리했습니다.")
    with col2:
        if st.button("점수 초기화 (현재 보기)", use_container_width=True):
            st.session_state.records[asg_id].loc[st.session_state.records[asg_id]["class"].isin(
                edited["class"].unique()
            ), "score"] = np.nan
            st.info("점수를 초기화했습니다.")
    with col3:
        if st.button("미완료 학생만 보기", use_container_width=True):
            st.session_state.records[asg_id] = st.session_state.records[asg_id].sort_values("completed").reset_index(drop=True)
            st.session_state._filter_incomplete = True
            st.experimental_rerun()

    # Export
    st.markdown("### 내보내기 / 백업")
    cur_df = st.session_state.records[asg_id].copy()
    # ensure datetimes to string
    if "submitted_at" in cur_df.columns:
        cur_df["submitted_at"] = pd.to_datetime(cur_df["submitted_at"], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
    csv_bytes = cur_df.to_csv(index=False).encode("utf-8-sig")
    st.download_button("현재 과제 현황 CSV 다운로드", csv_bytes, file_name=f"{asg_id}_submissions.csv", mime="text/csv", use_container_width=True)

    # Export all
    if st.button("전체 과제 ZIP로 내보내기", use_container_width=True):
        import zipfile, os, tempfile
        with tempfile.TemporaryDirectory() as td:
            for aid, df2 in st.session_state.records.items():
                df2 = df2.copy()
                if "submitted_at" in df2.columns:
                    df2["submitted_at"] = pd.to_datetime(df2["submitted_at"], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
                df2.to_csv(os.path.join(td, f"{aid}_submissions.csv"), index=False, encoding="utf-8-sig")
            zip_path = os.path.join(td, "all_assignments_export.zip")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for f in os.listdir(td):
                    if f.endswith(".csv"):
                        zf.write(os.path.join(td, f), arcname=f)
            with open(zip_path, "rb") as f:
                st.download_button("전체 과제 ZIP 다운로드", f, file_name="all_assignments_export.zip", mime="application/zip", use_container_width=True)

def render_home():
    st.title(APP_TITLE)
    st.write("학급/학년 과제의 **제출 여부, 점수, 링크, 피드백**을 간단히 관리하세요.")
    st.markdown("""
    **시작 방법**
    1. 왼쪽 사이드바에서 **명단 CSV**와 **과제 CSV**를 업로드합니다. (샘플 제공)
    2. 상단에서 과제를 선택하고, 표에서 완료 여부/점수/링크/피드백을 편집합니다.
    3. **CSV로 내보내기** 버튼으로 기록을 저장하세요.
    """)

    st.markdown("#### 데이터 요약")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**명단 미리보기**")
        st.dataframe(st.session_state.roster.head(10), use_container_width=True)
    with c2:
        st.markdown("**과제 목록 미리보기**")
        st.dataframe(st.session_state.assignments.head(10), use_container_width=True)

def main():
    st.set_page_config(page_title=APP_TITLE, page_icon="✅", layout="wide")
    init_state()
    sidebar()
    tabs = st.tabs(["대시보드", "과제 편집"])
    with tabs[0]:
        render_home()
    with tabs[1]:
        render_assignment_editor()

if __name__ == "__main__":
    main()
