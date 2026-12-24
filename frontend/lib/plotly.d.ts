declare module "plotly.js-basic-dist-min" {
  interface Plotly {
    react(
      element: HTMLElement,
      data: object[],
      layout: object,
      config: object,
    ): Promise<unknown>;
    purge(element: HTMLElement): void;
    Plots: { resize(element: HTMLElement): void };
  }
  const plotly: Plotly;
  export default plotly;
}
