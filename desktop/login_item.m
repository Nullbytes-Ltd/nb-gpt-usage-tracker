#import <ServiceManagement/ServiceManagement.h>

// Read or change the main application's login item on the Qt main thread.
int token_cat_login(int request) {
    @autoreleasepool {
        SMAppService *service = SMAppService.mainAppService;
        NSError *error = nil;
        if (request == 1 && service.status != SMAppServiceStatusEnabled) {
            if (service.status == SMAppServiceStatusRequiresApproval) {
                [SMAppService openSystemSettingsLoginItems];
                return 2;
            }
            if (![service registerAndReturnError:&error]) return -1;
        } else if (request == 0 && service.status != SMAppServiceStatusNotRegistered) {
            if (![service unregisterAndReturnError:&error]) return -1;
        }
        switch (service.status) {
            case SMAppServiceStatusEnabled: return 1;
            case SMAppServiceStatusRequiresApproval: return 2;
            case SMAppServiceStatusNotRegistered: return 0;
            default: return -1;
        }
    }
}
