import pandas as pd
import streamlit as st

from app_pages.common import banner, get_conn
from mlsbrand.engagement import ENGAGEMENT_RATE_DESCRIPTION, ENGAGEMENT_RATE_LABEL
from mlsbrand.export import posts_df
from mlsbrand.players import mark_reviewed

conn = get_conn()
st.title("Posts")
banner(conn)
df = posts_df(conn)
if df.empty:
    st.info("No posts yet. Use Collect to import authorized data.")
    st.stop()

names = dict(conn.execute("SELECT player_id, full_name FROM players").fetchall())
df["player"] = df.player_id.map(names)
df["date_utc"] = pd.to_datetime(df.timestamp_utc, utc=True).dt.date

with st.container(border=True):
    c1, c2, c3, c4 = st.columns(4)
    players = c1.multiselect("Player", sorted(df.player.dropna().unique()))
    dmin, dmax = df.date_utc.min(), df.date_utc.max()
    dr = c2.date_input("Date range (UTC)", (dmin, dmax), min_value=dmin, max_value=dmax)
    fmts = c3.multiselect("Format", sorted(df.format.dropna().unique()))
    mem = c4.multiselect("Membership at post", ["documented", "outside_membership", "unknown"])
    c5, c6, c7 = st.columns(3)
    text = c5.text_input("Search caption / handle / key")
    rev = c6.selectbox("Review status", ["any", "unreviewed", "reviewed", "flagged"])
    miss = c7.selectbox("Missingness", ["any", "likes missing", "comments missing", "followers missing", "any count missing"])

v = df
if players:
    v = v[v.player.isin(players)]
if isinstance(dr, tuple) and len(dr) == 2:
    v = v[(v.date_utc >= dr[0]) & (v.date_utc <= dr[1])]
if fmts:
    v = v[v.format.isin(fmts)]
if mem:
    v = v[v.membership_status.isin(mem)]
if text:
    t = text.lower()
    v = v[v.caption.fillna("").str.lower().str.contains(t, regex=False) | v.author_handle.fillna("").str.contains(t, regex=False)
          | v.canonical_key.str.lower().str.contains(t, regex=False)]
if rev != "any":
    v = v[v.review_status == rev]
if miss == "likes missing":
    v = v[v.likes.isna()]
elif miss == "comments missing":
    v = v[v.comments.isna()]
elif miss == "followers missing":
    v = v[v.followers_snapshot.isna()]
elif miss == "any count missing":
    v = v[v.likes.isna() | v.comments.isna()]

m1, m2, m3, m4 = st.columns(4)
m1.metric("Posts shown", len(v))
m2.metric("Likes missing", int(v.likes.isna().sum()))
m3.metric("Comments missing", int(v.comments.isna().sum()))
m4.metric("Multi-source posts", int((v.observation_count > 1).sum()))
st.caption(f"`{ENGAGEMENT_RATE_LABEL}`: {ENGAGEMENT_RATE_DESCRIPTION} Blank cells mean *not observed*, never zero.")

cols = ["canonical_key", "player", "author_handle", "timestamp_utc", "format", "permalink", "likes", "comments", "views",
        "likes_missing_reason", "comments_missing_reason", "followers_snapshot", "captured_at_utc", ENGAGEMENT_RATE_LABEL,
        "membership_status", "providers", "observation_count", "review_status", "review_note", "caption"]
edited = st.data_editor(
    v[cols], hide_index=True, use_container_width=True, key="posts_editor",
    disabled=[c for c in cols if c not in ("review_status", "review_note")],
    column_config={"permalink": st.column_config.LinkColumn(),
                   "review_status": st.column_config.SelectboxColumn(options=["unreviewed", "reviewed", "flagged"]),
                   ENGAGEMENT_RATE_LABEL: st.column_config.NumberColumn("capture-time eng. %", format="%.3f")})
reviewer = st.text_input("Reviewer ID (required to save review status)")
if st.button("Save review status", type="primary"):
    n = 0
    orig = v.set_index("canonical_key")
    for _, r in edited.iterrows():
        o = orig.loc[r.canonical_key]
        if r.review_status != o.review_status or (r.review_note or None) != (o.review_note or None):
            try:
                mark_reviewed(conn, r.canonical_key, reviewer, r.review_status, r.review_note or None)
                n += 1
            except ValueError as exc:
                st.error(f"{r.canonical_key}: {exc}")
    st.success(f"Updated {n} post(s).")
    if n:
        st.rerun()
st.caption("Thematic/sponsorship coding is done per coder on the Review page, so independent decisions stay separate.")
