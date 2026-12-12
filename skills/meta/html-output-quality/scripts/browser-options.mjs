export function browserLaunchOptions(args = {}, env = process.env) {
  const explicit = args.browserPath || args.browserChannel;
  const executablePath = explicit ? args.browserPath : env.HTML_QUALITY_BROWSER_PATH || env.WEB_ACCESS_BROWSER_PATH;
  const channel = explicit ? args.browserChannel : env.HTML_QUALITY_BROWSER_CHANNEL;
  if (executablePath && channel) throw new Error('浏览器路径和 channel 不能同时配置');
  return { headless: true, ...(executablePath ? { executablePath } : {}), ...(channel ? { channel } : {}) };
}
