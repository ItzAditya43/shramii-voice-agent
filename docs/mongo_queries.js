// MongoDB demo queries (mongosh "mongodb://127.0.0.1:27017/shramii" docs/mongo_queries.js)

// One saved document: the call with the vague time (test case 4)
printjson(db.call_sessions.findOne({ visit_id: "V04" }, { _id: 0 }));

// Every case sent to a human
db.call_sessions.find(
  { "handoff.required": true },
  { _id: 0, visit_id: 1, customer_name: 1, call_outcome: 1, "handoff.priority": 1, "handoff.reason": 1 }
).sort({ visit_id: 1 }).forEach(printjson);

// Urgent ones only
db.call_sessions.find({ "handoff.required": true, "handoff.priority": "urgent" }, { _id: 0, visit_id: 1, "extracted.urgent_reason": 1 }).forEach(printjson);

// Scheduling decisions with their one-line reasons
db.decision_logs.find({}, { _id: 0, subject_id: 1, action: 1, reason: 1 }).sort({ subject_id: 1 }).forEach(printjson);
