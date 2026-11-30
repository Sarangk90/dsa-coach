"""Business-logic services shared by the agent tools and the dashboard.

Unlike `dsa_coach/domain/` (pure functions, no I/O), modules here coordinate
DB writes with curriculum lookups and domain-level scheduling. They have no
knowledge of agent sessions or Streamlit - callers (agent tools, dashboard
actions) own the I/O-adjacent concerns specific to their surface.
"""
