/**
 * nxtrole-gmail.gs: sends job emails from YOUR Gmail to YOUR NxtRole every 15 minutes.
 *
 * What it can do: read your email (read-only: it cannot send, delete or change anything)
 * and send requests to the NxtRole address below. It sends only emails that match the job
 * search NxtRole gives it: alerts from job sites, and mail naming the companies you applied
 * to. Keep this file private: the key below lets whoever holds it send emails to your
 * NxtRole. Make a new key in NxtRole (Settings, Connections) to switch this one off.
 *
 * Setup:
 * 1. Project Settings (gear): tick "Show appsscript.json manifest file in editor".
 * 2. Replace appsscript.json with the manifest NxtRole shows beside this script.
 * 3. Paste this file as Code.gs, save, choose "install" above and press Run. Allow access.
 */
var NXTROLE = {
  url: "{{url}}",
  keyId: "{{key_id}}",
  secret: "{{secret}}",
};
var BODY_LIMIT = 10000;
// Few enough that a request stays under NxtRole's size limit in any alphabet.
var EMAILS_AT_A_TIME = 5;
var REMEMBERED = 500;

function install() {
  ScriptApp.getProjectTriggers().forEach(function (trigger) {
    if (trigger.getHandlerFunction() === "run") ScriptApp.deleteTrigger(trigger);
  });
  ScriptApp.newTrigger("run").timeBased().everyMinutes(15).create();
  var answer = send_({ ping: true });
  Logger.log("Connected. NxtRole will check: " + answer.query);
  run();
}

function run() {
  var properties = PropertiesService.getScriptProperties();
  var seen = JSON.parse(properties.getProperty("seen") || "[]");
  var query = send_({ ping: true }).query;
  var listed = Gmail.Users.Messages.list("me", { q: query, maxResults: 50 });
  var fresh = (listed.messages || [])
    .map(function (each) {
      return each.id;
    })
    .filter(function (id) {
      return seen.indexOf(id) === -1;
    })
    .reverse();
  for (var start = 0; start < fresh.length; start += EMAILS_AT_A_TIME) {
    var ids = fresh.slice(start, start + EMAILS_AT_A_TIME);
    send_({ emails: ids.map(read_) });
    // Remembered only after NxtRole has them.
    seen = seen.concat(ids).slice(-REMEMBERED);
    properties.setProperty("seen", JSON.stringify(seen));
  }
}

function read_(id) {
  var message = Gmail.Users.Messages.get("me", id, { format: "full" });
  var headers = {};
  (message.payload.headers || []).forEach(function (header) {
    headers[header.name.toLowerCase()] = header.value;
  });
  var address = /[\w.+-]+@([\w-]+(?:\.[\w-]+)+)/.exec(headers.from || "");
  return {
    message_id: id,
    from_domain: address ? address[1].toLowerCase() : "unknown",
    subject: String(headers.subject || "").slice(0, 300),
    received_at: new Date(Number(message.internalDate)).toISOString(),
    text: text_(message.payload).slice(0, BODY_LIMIT),
  };
}

/** The plain words of the message: the text part, or else the web part without tags. */
function text_(part) {
  var plain = find_(part, "text/plain");
  if (plain) return plain;
  return find_(part, "text/html")
    .replace(/<(style|script)[\s\S]*?<\/\1>/gi, " ")
    .replace(/<\/(p|div|tr|li|h\d)>|<br\s*\/?>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&");
}

function find_(part, type) {
  if (part.mimeType === type && part.body && part.body.data) {
    var data = part.body.data;
    var bytes = typeof data === "string" ? Utilities.base64DecodeWebSafe(data) : data;
    return Utilities.newBlob(bytes).getDataAsString("UTF-8");
  }
  var parts = part.parts || [];
  for (var i = 0; i < parts.length; i++) {
    var found = find_(parts[i], type);
    if (found) return found;
  }
  return "";
}

/** Signs the request with the key, so that NxtRole knows it is yours and unchanged. */
function send_(content) {
  var body = JSON.stringify(content);
  var time = String(Math.floor(Date.now() / 1000));
  var signature = Utilities.computeHmacSha256Signature(
    time + "." + body,
    NXTROLE.secret,
    Utilities.Charset.UTF_8
  )
    .map(function (byte) {
      return ("0" + (byte & 0xff).toString(16)).slice(-2);
    })
    .join("");
  var response = UrlFetchApp.fetch(NXTROLE.url + "/api/webhooks/gmail", {
    method: "post",
    contentType: "application/json",
    payload: body,
    headers: {
      "X-NxtRole-Key": NXTROLE.keyId,
      "X-NxtRole-Time": time,
      "X-NxtRole-Signature": signature,
    },
    muteHttpExceptions: true,
  });
  if (response.getResponseCode() >= 300) {
    throw new Error("NxtRole answered " + response.getResponseCode() + ": " +
      response.getContentText().slice(0, 200));
  }
  return JSON.parse(response.getContentText());
}
