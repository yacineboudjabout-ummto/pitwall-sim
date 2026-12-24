import type { components } from "./schema";

type Schemas = components["schemas"];
export type RaceSummary = Schemas["RaceSummary"];
export type RaceDetail = Schemas["RaceDetail"];
export type Driver = Schemas["Driver"];
export type Stint = Schemas["Stint"];
export type Stop = Schemas["Stop"];
export type Strategy = Schemas["Strategy"];
export type Outcome = Schemas["OutcomeView"];
export type Advice = Schemas["AdviceView"];
export type FieldAdvice = Schemas["FieldAdvice"];
export type Track = Schemas["TrackView"];
export type Timing = Schemas["TimingView"];
export type Media = Schemas["MediaView"];
export type Photo = Schemas["PhotoView"];
export type Outline = Schemas["Outline"];
export type Tyres = Schemas["TyresView"];
export type Call = Schemas["CallView"];
export type Undercut = Schemas["UndercutView"];
export type UndercutRequest = Schemas["UndercutRequest"];
export type Job = Schemas["JobView"];
export type Problem = Schemas["Problem"];
export type Backtest = Schemas["BacktestView"];
export type Health = Schemas["Health"];
export type Compound = "SOFT" | "MEDIUM" | "HARD";
export type AnyCompound = Stint["compound"];

const BASE = "/api/v1";

/** A failed request, with the server's advice on what to do next. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly problem: Problem,
  ) {
    super(problem.error);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE + path, init);
  } catch {
    throw new ApiError(0, {
      error: "The Pit-Wall server does not answer.",
      next_step: "Start it with `uv run pitwall serve`, then reload.",
    });
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const problem = body as Problem | null;
    throw new ApiError(
      response.status,
      problem?.next_step
        ? problem
        : {
            error: `The server answered with error ${response.status}.`,
            next_step: "Try again.",
          },
    );
  }
  return body as T;
}

const post = <T>(path: string, body?: unknown) =>
  request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

export const api = {
  health: () => request<Health>("/health"),
  races: () => request<RaceSummary[]>("/races"),
  race: (id: string) => request<RaceDetail>(`/races/${id}`),
  track: (id: string) => request<Track>(`/races/${id}/track`),
  timing: (id: string) => request<Timing>(`/races/${id}/timing`),
  outlines: () => request<Outline[]>("/outlines"),
  tyres: (id: string) => request<Tyres>(`/races/${id}/tyres`),
  backtest: () => request<Backtest>("/backtest"),
  prepare: (id: string) => post<Job>(`/races/${id}/prepare`),
  field: (id: string) => post<Job>(`/races/${id}/field`),
  optimize: (id: string, body: Schemas["OptimizeRequest"]) =>
    post<Job>(`/races/${id}/optimize`, body),
  simulate: (id: string, body: unknown, signal?: AbortSignal) =>
    request<Outcome>(`/races/${id}/simulate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    }),
  call: (id: string, driver: string, lap: number) =>
    post<Call>(`/races/${id}/call`, { driver, lap }),
  undercut: (id: string, body: UndercutRequest) =>
    post<Undercut>(`/races/${id}/undercut`, body),
  fetchSeason: (season: number) => post<Job>("/fetch", { season }),
  media: () => request<Media>("/media"),
  fetchMedia: (what: "photos" | "circuits") => post<Job>("/media", { what }),
  result: <T>(job: string) => request<T>(`/jobs/${job}/result`),
};

/** Follow a job until it ends, then return its result. */
export function follow<T>(
  job: Job,
  onProgress: (job: Job) => void,
  signal: AbortSignal,
): Promise<T> {
  onProgress(job);
  if (job.state === "done") return api.result<T>(job.job_id);
  return new Promise((resolve, reject) => {
    const events = new EventSource(`${BASE}/jobs/${job.job_id}/events`);
    const stop = () => events.close();
    signal.addEventListener("abort", stop);
    events.onmessage = (message: MessageEvent<string>) => {
      const now = JSON.parse(message.data) as Job;
      onProgress(now);
      if (now.state === "done") {
        stop();
        api.result<T>(now.job_id).then(resolve, reject);
      } else if (now.state === "failed") {
        stop();
        reject(
          new ApiError(
            422,
            now.problem ?? {
              error: "The job failed.",
              next_step: "Start it again.",
            },
          ),
        );
      }
    };
    events.onerror = () => {
      // The browser reconnects on its own, unless the server closed the stream for good.
      if (events.readyState === EventSource.CLOSED) {
        reject(
          new ApiError(0, {
            error: "Lost the connection to the server.",
            next_step: "Check that it still runs, then try again.",
          }),
        );
      }
    };
  });
}
