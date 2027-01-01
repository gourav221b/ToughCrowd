"use client";
import { useEffect } from "react";
import { call } from "@/lib/api";
import { isOver } from "@/lib/show";
import { useShow } from "@/lib/useShow";
import { Results } from "./Results";

export function RunView() {
  const { show, problem, follow, explain } = useShow();
  useEffect(() => {
    const id = new URLSearchParams(location.search).get("id");
    if (id) follow(id).catch(explain);
    else explain(undefined);
  }, [follow, explain]);
  return (
    <div className="page run-page">
      <div className="page-head">
        <div>
          <h1>{show?.run.title ?? (problem ? "This test could not be opened" : "Loading the test")}</h1>
          {show && <p>{show.run.mode === "ai" ? `AI models play the customers and the judge. ${show.run.tokens_used.toLocaleString("en")} of ${show.run.token_limit.toLocaleString("en")} tokens used.` : "The customers follow scripts, so no model was used."}</p>}
        </div>
        {show && !isOver(show) && show.run.mode === "ai" && <button type="button" className="secondary" onClick={() => call(`/api/runs/${show.run.id}/cancel`, { method: "POST" }).catch(explain)}>Stop this test</button>}
      </div>
      {!show && !problem && <div id="person-check" />}
      {problem && <p className="problem" role="alert">{problem}</p>}
      {show && <div className="panel"><Results show={show} live /></div>}
    </div>
  );
}
