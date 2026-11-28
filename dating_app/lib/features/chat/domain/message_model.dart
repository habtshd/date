class MessageModel {
  final String id;
  final String conversationId;
  final String senderId;
  final String text;
  final DateTime createdAt;
  final bool isDelivered;
  final bool isRead;

  const MessageModel({
    required this.id,
    required this.conversationId,
    required this.senderId,
    required this.text,
    required this.createdAt,
    this.isDelivered = true,
    this.isRead = false,
  });

  bool isOutgoing(String currentUserId) {
    if (senderId == 'me' || senderId == 'current_user' || senderId == 'self') {
      return true;
    }
    if (currentUserId.isNotEmpty && (senderId == currentUserId || senderId == 'me')) {
      return true;
    }
    return false;
  }

  factory MessageModel.fromJson(Map<String, dynamic> json) {
    final map = (json.containsKey('message') && json['message'] is Map<String, dynamic>)
        ? json['message'] as Map<String, dynamic>
        : (json.containsKey('data') && json['data'] is Map<String, dynamic>)
            ? json['data'] as Map<String, dynamic>
            : json;

    final rawText = map['text']?.toString() ??
        map['content']?.toString() ??
        map['body']?.toString() ??
        map['message']?.toString() ??
        '';

    return MessageModel(
      id: map['id']?.toString() ?? '',
      conversationId: map['conversationId']?.toString() ?? '',
      senderId: map['senderId']?.toString() ?? '',
      text: rawText,
      createdAt: DateTime.tryParse(map['createdAt']?.toString() ?? '') ?? DateTime.now(),
      isDelivered: map['isDelivered'] != false,
      isRead: map['isRead'] == true,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'conversationId': conversationId,
      'senderId': senderId,
      'text': text,
      'content': text,
      'createdAt': createdAt.toIso8601String(),
    };
  }
}
