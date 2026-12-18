import pandas as pd
import streamlit as st

from app_pages.common import banner, get_conn, q
from mlsbrand import coding
from mlsbrand.config import CODEBOOK_VERSION

conn = get_conn()
st.title("Review & coding")
banner(conn)
st.caption(f"Codebook {CODEBOOK_VERSION} (provisional; informed by Arai et al. 2014 and Doyle et al. 2020, not a reproduction "
           "of either instrument). A brand tag alone is never evidence of paid sponsorship.")

tab_code, tab_adj, tab_kappa, tab_book = st.tabs(["Code posts", "Adjudicate", "Agreement (Cohen's κ)", "Codebook"])

with tab_code:
    coder = st.text_input("Your coder ID", key="coder_id")
    if st.button("Refresh rule-based suggestions"):
        st.success(f"{coding.refresh_rule_suggestions(conn)} suggestions generated (stored separately from coding).")
    if not coder:
        st.info("Enter a coder ID to see your queue.")
    else:
        queue = q(conn, """SELECT p.canonical_key, p.author_handle, p.timestamp_utc, p.format, p.permalink, p.caption
                           FROM posts p WHERE p.in_window=1 AND NOT EXISTS (SELECT 1 FROM coding c WHERE c.canonical_key=p.canonical_key
                           AND c.coder_id=? AND c.role='independent' AND c.codebook_version=?) ORDER BY p.timestamp_utc""",
                  (coder, CODEBOOK_VERSION))
        done = q(conn, "SELECT canonical_key FROM coding WHERE coder_id=? AND role='independent'", (coder,))
        st.caption(f"Queue: {len(queue)} uncoded in-window posts · {len(done)} coded by {coder}")
        mode = st.radio("Select from", ["My queue", "Already coded by me (edit)"], horizontal=True)
        keys = queue.canonical_key.tolist() if mode == "My queue" else done.canonical_key.tolist()
        if keys:
            key = st.selectbox("Post", keys)
            post = conn.execute("SELECT * FROM posts WHERE canonical_key=?", (key,)).fetchone()
            prev = conn.execute("SELECT * FROM coding WHERE canonical_key=? AND coder_id=? AND role='independent' AND codebook_version=?",
                                (key, coder, CODEBOOK_VERSION)).fetchone()
            left, right = st.columns([3, 2])
            with left:
                st.markdown(f"**@{post['author_handle']}** · {post['timestamp_utc']} · {post['format']}")
                if post["permalink"]:
                    st.markdown(f"[Open permalink]({post['permalink']}) — check for a *Paid partnership* label there.")
                st.text_area("Caption", post["caption"] or "(no caption stored)", disabled=True, height=140)
            with right:
                sug = q(conn, "SELECT field, suggested_value, evidence, source FROM suggestions WHERE canonical_key=?", (key,))
                st.markdown("**Provisional rule-based suggestions — NOT decisions**")
                if sug.empty:
                    st.caption("None (or not yet generated).")
                else:
                    st.dataframe(sug, hide_index=True, use_container_width=True)
                st.caption("AI classification: disabled (requires documented approval).")
            with st.form("code_form"):
                vals = {}
                cols = st.columns(3)
                for i, (f, spec) in enumerate(coding.CODEBOOK.items()):
                    opts = [""] + [x for x in spec["values"] if x]
                    cur = (prev[f] if prev else None) or ""
                    vals[f] = cols[i % 3].selectbox(f, opts, index=opts.index(cur) if cur in opts else 0, help=spec["definition"])
                vals["brand_name"] = st.text_input("brand_name", (prev["brand_name"] if prev else "") or "")
                vals["evidence"] = st.text_area("evidence (quote text or describe what is visible; required for confirmed)",
                                                (prev["evidence"] if prev else "") or "")
                vals["notes"] = st.text_input("notes", (prev["notes"] if prev else "") or "")
                if st.form_submit_button("Save my independent coding", type="primary"):
                    try:
                        coding.save_coding(conn, key, coder, vals)
                        st.success("Saved.")
                    except ValueError as exc:
                        st.error(str(exc))
        else:
            st.success("Nothing to show.")

with tab_adj:
    multi = q(conn, """SELECT canonical_key, COUNT(*) AS n_coders FROM coding WHERE role='independent' AND codebook_version=?
                       GROUP BY canonical_key HAVING COUNT(*)>=2""", (CODEBOOK_VERSION,))
    if multi.empty:
        st.info("No posts have two or more independent codings yet.")
    else:
        key = st.selectbox("Post with ≥2 independent codings", multi.canonical_key.tolist(), key="adj_key")
        indep = q(conn, "SELECT * FROM coding WHERE canonical_key=? AND role='independent'", (key,))
        st.dataframe(indep.set_index("coder_id")[coding.CODING_FIELDS].T, use_container_width=True)
        adjudicator = st.text_input("Adjudicator ID")
        with st.form("adj_form"):
            vals = {}
            cols = st.columns(3)
            for i, (f, spec) in enumerate(coding.CODEBOOK.items()):
                opts = [""] + [x for x in spec["values"] if x]
                vals[f] = cols[i % 3].selectbox(f, opts, key=f"adj_{f}", help=spec["definition"])
            vals["brand_name"] = st.text_input("brand_name", key="adj_bn")
            vals["evidence"] = st.text_area("evidence", key="adj_ev")
            vals["notes"] = st.text_input("adjudication notes", key="adj_notes")
            if st.form_submit_button("Save adjudicated label (originals are preserved)"):
                try:
                    coding.save_coding(conn, key, adjudicator, vals, role="adjudicated")
                    st.success("Adjudicated label saved.")
                except ValueError as exc:
                    st.error(str(exc))

with tab_kappa:
    coders = [r[0] for r in conn.execute("SELECT DISTINCT coder_id FROM coding WHERE role='independent' ORDER BY 1")]
    if len(coders) < 2:
        st.info("Agreement needs two coders with independent codings.")
    else:
        a = st.selectbox("Coder A", coders, index=0)
        b = st.selectbox("Coder B", coders, index=1)
        if a != b:
            rep = pd.DataFrame(coding.agreement_report(conn, a, b))
            st.dataframe(rep, hide_index=True, use_container_width=True)
            st.caption("κ computed only over posts both coders coded with a non-blank value for that field. "
                       "Small n and skewed prevalence make κ unstable; report n and raw agreement alongside it.")

with tab_book:
    st.dataframe(pd.DataFrame([{"field": k, "values": ", ".join(x for x in v["values"] if x), "definition": v["definition"]}
                               for k, v in coding.CODEBOOK.items()]), hide_index=True, use_container_width=True)
