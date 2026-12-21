Setting.rest_api_enabled = '1'
admin = User.find_by_login('admin')
admin.must_change_passwd = false; admin.save!
dev = User.new(firstname: 'Dev', lastname: 'One', mail: 'dev@example.com'); dev.login = 'dev'; dev.password = 'flint-dev-local-1'; dev.save!
p = Project.create!(name: 'Demo', identifier: 'demo', is_public: false, tracker_ids: Tracker.pluck(:id))
p.enabled_module_names = %w[issue_tracking time_tracking news documents files wiki repository boards calendar gantt]
Member.create!(project: p, user: dev, roles: [Role.find_by(name: 'Developer')])
puts "ADMIN #{admin.id} #{admin.api_key}"
puts "DEV #{dev.id} #{dev.api_key}"
puts "PROJECT #{p.id}"
puts IssueStatus.all.map { |s| "#{s.id}=#{s.name}#{s.is_closed ? '(closed)' : ''}" }.join(' ')
puts Tracker.all.map { |t| "#{t.id}=#{t.name}" }.join(' ')
puts IssuePriority.all.map { |t| "#{t.id}=#{t.name}" }.join(' ')
